"""Offline Chromium smoke test of a local production build with synthetic API responses."""
import os
from pathlib import Path
from subprocess import Popen
from urllib.parse import urlsplit
from urllib.request import urlopen
from time import sleep
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:35187"
USER = dict(id="11111111-1111-1111-1111-111111111111", email="qa@example.com", full_name="QA User")
session = {}
calls = []

def respond(route):
    url = urlsplit(route.request.url)
    if url.netloc == "127.0.0.1:35187" and "/api/v1/" not in url.path:
        return route.continue_()
    headers = {"Access-Control-Allow-Origin": BASE, "Access-Control-Allow-Credentials": "true",
               "Access-Control-Allow-Headers": "authorization,content-type,x-business-id",
               "Access-Control-Allow-Methods": "GET,POST,OPTIONS"}
    if route.request.method == "OPTIONS":
        return route.fulfill(status=204, headers=headers)
    calls.append(url.path)
    if url.path.endswith("/auth/login"):
        return route.fulfill(json=dict(user=USER, access_token="offline", refresh_token=None,
                                      memberships=session["memberships"], workspace=session["active_workspace"]), headers=headers)
    if url.path.endswith("/auth/me"):
        return route.fulfill(json=session, headers=headers)
    if url.path.endswith("/clients"):
        return route.fulfill(json=[dict(id=USER["id"], name="QA client")], headers=headers)
    if url.path.endswith("/projects"):
        return route.fulfill(json=[], headers=headers)
    return route.fulfill(status=503, json={"detail":"Offline fixture"}, headers=headers)

def run():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        for width, mode in [(375,"ceo"), (768,"held"), (1440,"none"), (1440,"owner"),
                            (1024,"admin"), (768,"employee"), (375,"client")]:
            ceo, suspended = mode == "ceo", mode == "held"
            ws = None
            if mode in {"owner","employee","admin","client"}:
                ws = dict(business_id=USER["id"],business_name="Test",business_slug="test",status="active",
                          role="employee" if mode=="admin" else mode, is_founder=mode=="owner",
                          access_kind="admin" if mode in ("owner","admin") else mode, capabilities=["projects"])
            dest = "/projects" if ws else "/platform"
            session.update(user=USER, memberships=[ws] if ws else [], active_workspace=ws, is_platform_ceo=ceo,
                           account_state="suspended" if suspended else "active", recommended_destination=dest)
            page = browser.new_page(viewport={"width":width,"height":880}, service_workers="block")
            page.route("**/*", respond)
            errors = []
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.set_default_timeout(12000)
            page.goto(BASE + "/login", wait_until="networkidle")
            page.locator('input[type=email]').fill(USER["email"])
            page.locator('input[type=password]').fill("Offline-test-123!")
            page.locator('button[type=submit]').first.click()
            page.wait_for_url("**" + dest)
            if ws:
                page.get_by_text("No projects visible for your current view.").wait_for()
                if mode == "client":
                    assert not page.get_by_role("button",name="New Project").count()
                    assert not page.get_by_role("button",name="Propose Project").count()
                else:
                    action = "Propose Project" if mode == "employee" else "New Project"
                    page.get_by_role("button",name=action,exact=True).click()
                    assert page.get_by_text("Publish immediately to Client Portal").count() == int(mode=="owner")
            elif ceo:
                page.get_by_label("Six-digit authenticator code").fill("123456")
                page.get_by_role("button",name="Verify",exact=True).click()
                page.get_by_role("alert").first.wait_for()
            elif suspended:
                page.get_by_text("Account Suspended",exact=True).wait_for()
            else:
                page.get_by_role("link",name="Request Company Connection",exact=False).first.wait_for()
            assert not errors, errors
            assert not any("/platform/" in p for p in calls), calls
            print("PASS",width,mode,flush=True)
            page.close()
        # Exercise every app page in a clean signed-out context. Protected
        # pages must complete the client-side redirect, not just serve HTML.
        public = {"/login","/register","/register-member","/join","/accept-invite",
                  "/activate","/forgot-password","/reset-password"}
        root = ROOT / "src" / "app"
        guest = browser.new_page(service_workers="block")
        guest.route("**/*", respond)
        guest.set_default_timeout(15000)
        failures = []
        guest.on("pageerror", lambda exc: failures.append(str(exc)))
        paths = sorted({"/" + str(p.parent.relative_to(root).as_posix()).replace("[id]",USER["id"])
                        for p in root.rglob("page.tsx")})
        for path in paths:
            path = "/" if path == "/." else path
            result = guest.goto(BASE+path, wait_until="domcontentloaded")
            assert result and result.ok, path
            if path not in public:
                guest.wait_for_url("**/login?next=**")
                guest.locator("input[type=email]").wait_for()
            else:
                guest.locator("main").first.wait_for()
            assert not failures, (path, failures)
        print("PASS guest navigation",len(paths),"pages",flush=True)
        guest.close()
        browser.close()

if __name__ == "__main__":
    server = Popen(["node","node_modules/next/dist/bin/next","start","-H","127.0.0.1","-p","35187"],
                   cwd=ROOT,env={**os.environ,"NEXT_TELEMETRY_DISABLED":"1"})
    try:
        for _ in range(60):
            if server.poll() is not None:
                raise RuntimeError("Local server stopped")
            try:
                with urlopen(BASE + "/login",timeout=3):
                    break
            except OSError:
                sleep(.5)
        run()
    finally:
        server.terminate()
        server.wait(timeout=15)
