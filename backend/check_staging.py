"""Read-only network checks. Does not display credentials, URLs, or response bodies."""
import logging
import os
import socket
import ssl
from pathlib import Path

import httpx

from app.core.config import Settings


PROJECT = "https://pekzbvylferbhtnpaysu.supabase.co"
MEMORY = "https://api.hindsight.vectorize.io"


def probe(client, name, url, headers, model=None):
    if not all(headers.values()):
        print(name, "missing configuration")
        return False
    try:
        with client.stream("GET", url, headers=headers) as response:
            status = response.status_code
            if not response.is_success:
                print(name, status, {401: "authentication", 403: "permission", 404: "resource missing",
                                    429: "rate limit"}.get(status, "HTTP error"))
                return False
            if "json" not in response.headers.get("content-type", ""):
                print(name, "unexpected response type")
                return False
            if model:
                response.read()
                if not any(m.get("id") == model for m in response.json()["data"]):
                    print(name, "connected but model unavailable")
                    return False
            print(name, "HTTP", status)
            return True
    except httpx.HTTPError as error:
        cause = error
        while cause:
            if isinstance(cause, ssl.SSLCertVerificationError):
                print(name, "certificate verification failed")
                return False
            cause = cause.__cause__
        try:
            socket.getaddrinfo(httpx.URL(url).host, 443)
        except socket.gaierror as failure:
            print(name, "DNS failure", failure.errno)
            return False
        print(name, type(error).__name__)
    except Exception as error:
        print(name, "application error", type(error).__name__)
    return False


def main():
    logging.disable(logging.CRITICAL)
    s = Settings(_env_file=Path(__file__).with_name(".env"))
    if (s.APP_ENV != "staging" or s.SUPABASE_URL.rstrip("/") != PROJECT
            or s.HINDSIGHT_BASE_URL.rstrip("/") != MEMORY):
        print("Unexpected target. No requests sent.")
        return 2
    if os.getenv("CODEX_SANDBOX_NETWORK_DISABLED") == "1":
        print("Execution environment reports disabled networking.")
    private = {"apikey": s.SUPABASE_SERVICE_ROLE_KEY}
    with httpx.Client(timeout=8, follow_redirects=False) as c:
        checks = [
            probe(c, "Supabase Auth settings", PROJECT + "/auth/v1/settings", {"apikey": s.SUPABASE_ANON_KEY}),
            probe(c, "Supabase REST", PROJECT + "/rest/v1/", private),
            probe(c, "Documents schema", PROJECT + "/rest/v1/documents?select=id,file_sha256&limit=0", private),
            probe(c, "Storage", PROJECT + "/storage/v1/bucket", private),
            probe(c, "Document bucket", PROJECT + "/storage/v1/bucket/client-documents", private),
            probe(c, "Hindsight", MEMORY + "/v1/default/banks",
                  {"Authorization": "Bearer " + s.HINDSIGHT_API_KEY if s.hindsight_configured else ""}),
            probe(c, "Groq model catalog", "https://api.groq.com/openai/v1/models",
                  {"Authorization": "Bearer " + s.GROQ_API_KEY if s.groq_configured else ""}, s.GROQ_MODEL),
        ]
    return 0 if all(checks) else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print("Configuration or runtime error", type(error).__name__)
        raise SystemExit(2)
