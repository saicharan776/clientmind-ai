"""Run from backend using .venv/Scripts/python.exe -B tests/run_offline.py."""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    for key in list(os.environ):
        if key.upper().startswith(("SUPABASE_", "GROQ_", "HINDSIGHT_", "NEXT_PUBLIC_", "APP_", "PYTEST_")):
            os.environ.pop(key)
    os.environ["APP_ENV"] = "test"
    os.environ["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(ROOT))
    attempts = []

    def isolate(event, args):
        if event in {"socket.connect", "socket.getaddrinfo", "socket.sendto", "socket.gethostbyname"}:
            # Windows asyncio uses a loopback TCP socket pair for its internal wakeup pipe.
            if event == "socket.connect" and isinstance(args[1], tuple) and args[1][0] in {"127.0.0.1", "::1"}:
                return
            attempts.append(event)
            raise RuntimeError("Network disabled in offline tests")
        if event == "open" and isinstance(args[0], str) and Path(args[0]).name.lower() in {".env", ".env.local"}:
            raise RuntimeError("Environment file disabled in offline tests")

    sys.addaudithook(isolate)
    import pytest

    with tempfile.TemporaryDirectory() as directory:
        previous = Path.cwd()
        try:
            os.chdir(directory)
            result = pytest.main(["-p", "pytest_asyncio.plugin", "-q", "-p", "no:cacheprovider", "--tb=short", str(ROOT / "tests")])
        finally:
            os.chdir(previous)
    print("Blocked network attempts:", len(attempts))
    return int(result) or int(bool(attempts))


if __name__ == "__main__":
    raise SystemExit(main())
