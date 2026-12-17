"""Validate local staging configuration without printing values.

Run with --sync-public to fill blank frontend public fields. No provider calls.
"""
from pathlib import Path
import argparse
import base64
import json
import re
import sys

from dotenv import dotenv_values
from app.core.config import Settings

ROOT = Path(__file__).resolve().parent.parent


def public_key(value, project):
    if re.fullmatch(r"sb_publishable_[A-Za-z0-9_-]+", value):
        return True
    try:
        _, payload, _ = value.split(".")
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        return claims.get("role") == "anon" and claims.get("ref") == project
    except (ValueError, TypeError, AttributeError):
        return False


def check(sync=False):
    backend = ROOT / "backend/.env"
    frontend = ROOT / "frontend/.env.local"
    settings = Settings(_env_file=backend)
    if settings.APP_ENV != "staging":
        raise ValueError
    raw = dotenv_values(backend, interpolate=False)
    current = dotenv_values(frontend, interpolate=False)
    allowed = {"NEXT_PUBLIC_SUPABASE_URL", "NEXT_PUBLIC_SUPABASE_ANON_KEY", "NEXT_PUBLIC_API_BASE_URL"}
    if set(current) != allowed:
        print("Review frontend fields. No changes made.")
        return False
    url = settings.SUPABASE_URL.rstrip("/")
    key = settings.SUPABASE_ANON_KEY
    project = re.fullmatch(r"https://([a-z0-9-]+)\.supabase\.co", url)
    safe = bool(project and public_key(key, project.group(1)) and
                key not in {settings.SUPABASE_SERVICE_ROLE_KEY, settings.SUPABASE_JWT_SECRET,
                            settings.HINDSIGHT_API_KEY, settings.GROQ_API_KEY} and
                key == raw.get("SUPABASE_ANON_KEY") and settings.SUPABASE_URL == raw.get("SUPABASE_URL"))
    expected = {"NEXT_PUBLIC_SUPABASE_URL": url, "NEXT_PUBLIC_SUPABASE_ANON_KEY": key}
    if safe and sync:
        before = frontend.read_bytes()
        after = before
        for field, value in expected.items():
            if current[field] == value:
                continue
            if current[field]:
                print("Existing frontend setting differs. No changes made.")
                return False
            pattern = rb"(?m)^" + field.encode() + rb"=[ \t]*(?=\r?$)"
            after, n = re.subn(pattern, (field + "=" + value).encode(), after)
            if n != 1:
                raise ValueError
        if after != before and frontend.read_bytes() == before:
            frontend.write_bytes(after)
            current = dotenv_values(frontend, interpolate=False)
    checks = {
        "Supabase public fields match": safe and all(current[k] == v for k,v in expected.items()),
        "Supabase server settings present": settings.supabase_configured and key != settings.SUPABASE_SERVICE_ROLE_KEY,
        "Hindsight settings present": settings.hindsight_configured,
        "Groq settings present": settings.groq_configured and bool(settings.GROQ_MODEL),
        "API prefix matches": (current.get("NEXT_PUBLIC_API_BASE_URL") or "").endswith(settings.API_V1_PREFIX),
    }
    for name, result in checks.items():
        print(name, "OK" if result else "INCOMPLETE")
    return all(checks.values())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--sync-public", action="store_true")
    try:
        sys.exit(0 if check(parser.parse_args().sync_public) else 1)
    except Exception:
        print("Configuration validation failed. Review the local staging files.")
        sys.exit(2)
