"""Run against a Next production build with NEXT_PUBLIC_API_BASE_URL=/api/v1."""
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen
import json

root = Path(__file__).resolve().parents[2]
browser = Path(os.environ.get("CLIENTMIND_TEST_BROWSER",str(Path(os.environ["ProgramFiles(x86)"]) / "Microsoft/Edge/Application/msedge.exe")))
services = []
base = "http://127.0.0.1:3322"
def start(args, cwd):
    services.append(subprocess.Popen(args, cwd=cwd, creationflags=subprocess.CREATE_NO_WINDOW,
                                     stdout=subprocess.DEVNULL, stderr=None))

def get(url):
    with urlopen(url, timeout=4) as response:
        return response.read()

def check():
    # Only run against an isolated same-origin build with simulated services.
    chunks = list((root/"frontend/.next/static/chunks").rglob("*.js"))
    if not any('apiBaseUrl:"/api/v1"' in p.read_text(encoding="utf-8") for p in chunks):
        raise RuntimeError("Rebuild the test frontend with NEXT_PUBLIC_API_BASE_URL=/api/v1")
    start([shutil.which("node"), "node_modules/next/dist/bin/next", "start", "-H", "127.0.0.1", "-p", "3321"], root/"frontend")
    start([sys.executable,"-m","tests.browser_fixture"], root/"backend")
    for _ in range(45):
        if any(p.poll() is not None for p in services):
            raise RuntimeError("Test service failed to start")
        try:
            get(base+"/fixture")
            get(base+"/register")
            break
        except OSError:
            time.sleep(.5)
    else:
        raise RuntimeError("Test servers unavailable")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        start([browser,"--headless=new","--disable-gpu","--disable-background-networking","--no-first-run",
               "--user-data-dir="+profile,base+"/fixture"],root)
        try:
            previous = ""
            for _ in range(55):
                if services[-1].poll() is not None:
                    raise RuntimeError(f"Headless browser exited {services[-1].returncode}")
                status = json.loads(get(base+"/fixture-status"))["result"]
                if status != previous:
                    print(status[len(previous):] if status.startswith(previous) else status, flush=True)
                    previous = status
                if "FAILED" in status:
                    return 1
                if status.endswith("DONE"):
                    return 0
                time.sleep(.6)
            raise RuntimeError("Browser checks timed out")
        finally:
            services[-1].terminate()
            services[-1].wait()

if __name__ == "__main__":
    try:
        sys.exit(check())
    finally:
        for process in reversed(services):
            if process.poll() is None:
                process.terminate()
                process.wait()
