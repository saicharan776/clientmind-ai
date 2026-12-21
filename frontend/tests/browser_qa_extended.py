"""Extended local Chromium E2E UI & button QA across roles, capabilities, and 8 viewports."""
import os
from pathlib import Path
from subprocess import Popen
from time import sleep
from urllib.parse import urlsplit
from urllib.request import urlopen

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:35189"
USER = dict(id="11111111-1111-1111-1111-111111111111", email="qa@example.com", full_name="QA User")
BIZ = dict(
    id=USER["id"],
    name="QA Studio",
    slug="qa-studio",
    industry="Technology",
    created_by=USER["id"],
    hindsight_bank_id="biz_" + USER["id"],
    bank_status="active",
    created_at="2026-12-01T00:00:00Z",
)

session = {}
blocked_calls = []


def respond(route):
    url = urlsplit(route.request.url)
    if url.netloc == "127.0.0.1:35189" and "/api/v1/" not in url.path:
        return route.continue_()
    headers = {
        "Access-Control-Allow-Origin": BASE,
        "Access-Control-Allow-Credentials": "true",
        "Access-Control-Allow-Headers": "authorization,content-type,x-business-id",
        "Access-Control-Allow-Methods": "GET,POST,PUT,PATCH,DELETE,OPTIONS",
    }
    if route.request.method == "OPTIONS":
        return route.fulfill(status=204, headers=headers)
    if url.path.endswith("/auth/login"):
        return route.fulfill(
            json=dict(
                user=USER,
                access_token="offline-qa",
                refresh_token=None,
                memberships=session["memberships"],
                workspace=session["active_workspace"],
            ),
            headers=headers,
        )
    if url.path.endswith("/auth/me"):
        return route.fulfill(json=session, headers=headers)
    if url.path.endswith("/auth/logout"):
        return route.fulfill(json={"message": "Logged out successfully."}, headers=headers)
    if url.path.endswith("/notifications"):
        return route.fulfill(json={"unread_count": 1, "items": []}, headers=headers)
    if url.path.endswith("/notifications/preferences"):
        return route.fulfill(json={"email_enabled": True, "digest_mode": "immediate"}, headers=headers)
    if url.path.endswith("/dashboard/overview"):
        return route.fulfill(
            json={
                "business_id": USER["id"],
                "role": session["active_workspace"]["role"],
                "hindsight_bank_id": "biz_" + USER["id"],
                "bank_status": "active",
                "clients": {"total": 1, "active": 1, "inactive": 0, "archived": 0},
                "recent_interactions_count": 1,
                "recent_interactions": [],
                "pending_commitments_count": 0,
                "awaiting_approval_count": 0,
                "memory": {"total_events": 1, "retained": 1, "recalled": 0, "reflected": 0, "failed": 0, "recent": []},
                "upcoming_commitments": [],
            },
            headers=headers,
        )
    if url.path.endswith("/portal/overview"):
        return route.fulfill(
            json={
                "business_id": USER["id"],
                "business_name": "QA Studio",
                "client": {"id": USER["id"], "name": "QA Portal Client", "company_name": "Acme Corp", "status": "active"},
                "shared_interactions": [],
                "shared_commitments": [],
                "shared_documents": [],
            },
            headers=headers,
        )
    if url.path.endswith("/projects"):
        if session["active_workspace"].get("capabilities") == ["messages"]:
            blocked_calls.append(url.path)
        return route.fulfill(json=[], headers=headers)
    if url.path.endswith("/reports/client"):
        return route.fulfill(
            json={"client_id": USER["id"], "projects_published": 1, "milestones_published": 0, "tasks_published": 0, "tasks_completed": 0, "feedback_submitted": 0},
            headers=headers,
        )
    if url.path.endswith("/reports/company"):
        return route.fulfill(
            json={
                "business_id": USER["id"], "projects_total": 1, "projects_active": 1, "projects_closed": 0,
                "tasks_total": 0, "tasks_completed": 0, "tasks_overdue": 0, "tasks_undated_open": 0,
                "on_time_rate": None, "first_pass_approval_rate": None, "client_satisfaction_avg": None,
                "feedback_count": 0, "change_requests_open": 0,
            },
            headers=headers,
        )
    if url.path.endswith("/businesses/current"):
        return route.fulfill(json=BIZ, headers=headers)
    if url.path.endswith("/businesses/current/members") or url.path.endswith("/businesses/current/invitations") or url.path.endswith("/businesses/current/requests") or url.path.endswith("/businesses/current/employees"):
        return route.fulfill(json=[], headers=headers)
    if url.path.endswith("/clients") or url.path.endswith("/reports/me"):
        blocked_calls.append(url.path)
        return route.fulfill(status=403, json={"detail": "Blocked in capability test"}, headers=headers)
    return route.fulfill(json=[], headers=headers)


def login_as(page, mode, capabilities=None, next_path=None):
    ws = None
    if mode in ("owner", "admin", "employee", "client"):
        ws = dict(
            business_id=USER["id"],
            business_name="QA Studio",
            business_slug="qa-studio",
            status="active",
            role="employee" if mode == "admin" else mode,
            is_founder=(mode == "owner"),
            access_kind="admin" if mode in ("owner", "admin") else mode,
            capabilities=capabilities if capabilities is not None else ["clients", "projects", "team", "reports", "ai", "settings"],
        )
    dest = next_path or ("/portal" if mode == "client" else "/")
    session.update(
        user=USER,
        memberships=[ws] if ws else [],
        active_workspace=ws,
        is_platform_ceo=False,
        account_state="active",
        recommended_destination="/portal" if mode == "client" else "/",
    )
    login_url = f"{BASE}/login?next={next_path}" if next_path else f"{BASE}/login"
    page.goto(login_url, wait_until="domcontentloaded")
    page.locator("#login-email").fill(USER["email"])
    page.locator("#login-password").fill("QaPassword123!")
    page.locator('button[type="submit"]').first.click()
    page.wait_for_url("**" + dest, timeout=15000)


def run():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)

        # Same owner, different directories. Exercise the actual selector in both directions.
        second = "22222222-2222-2222-2222-222222222222"
        names = {USER["id"]: "Original directory marker", second: "Indigo directory marker"}
        def multi(route):
            path = urlsplit(route.request.url).path
            if route.request.method == "GET" and "/api/v1/" in path:
                selected = route.request.headers.get("x-business-id", USER["id"])
                if path.endswith("/auth/me"):
                    if len(session["memberships"]) == 1:
                        session["memberships"].append(dict(session["memberships"][0],
                            business_id=second, business_name="Indigo", business_slug="indigo"))
                    session["active_workspace"] = next(w for w in session["memberships"] if w["business_id"] == selected)
                if path.endswith("/clients"):
                    return route.fulfill(json=[dict(id=selected, business_id=selected,
                        name=names[selected], status="active", created_at=BIZ["created_at"])],
                        headers={"Access-Control-Allow-Origin":BASE,"Access-Control-Allow-Credentials":"true"})
            return respond(route)
        page = browser.new_page(service_workers="block")
        page.route("**/*", multi)
        activation_requests = []
        page.on("request", lambda req: activation_requests.append(req.url)
                if urlsplit(req.url).path.endswith("/activations/accept") else None)
        for _ in range(2):
            login_as(page, "owner", next_path="/clients")
            for target in (USER["id"], second, USER["id"]):
                page.locator("#workspace-switcher").select_option(target)
                page.get_by_text(names[target], exact=True).first.wait_for(timeout=15000)
                assert all(page.get_by_text(name, exact=True).count()==0 for k,name in names.items() if k!=target)
                assert page.locator('input[name="activation"]').count() == 0
            page.locator('[aria-label="Sign out"]').click()
            page.wait_for_url(BASE+"/login", timeout=15000)
        assert not activation_requests
        page.close()
        print("PASS same-owner workspace switching and directory isolation",flush=True)

        # 1. Check 8 responsive viewports for owner & mobile nav drawer open/close
        for width in [320, 375, 390, 768, 1024, 1366, 1440, 1920]:
            page = browser.new_page(viewport={"width": width, "height": 900}, service_workers="block")
            page.route("**/*", respond)
            errs = []
            page.on("pageerror", lambda e: errs.append(str(e)))
            login_as(page, "owner")
            page.get_by_text("Welcome back, QA").wait_for(timeout=10000)
            overflow = page.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth")
            assert not overflow, f"Overflow on owner / at {width}px"
            # Live sidebar must NOT render DemoScopeGate preview links
            assert page.locator('a[href="/interactions"]').count() == 0
            assert page.locator('a[href="/documents"]').count() == 0
            assert page.locator('a[href="/commitments"]').count() == 0
            assert page.locator('a[href="/memory"]').count() == 0
            assert page.locator('a[href="/portal"]').count() == 0
            if width < 1024:
                page.get_by_role("button", name="Open navigation menu").click()
                page.get_by_role("button", name="Close navigation menu").click()
            assert not errs, (width, errs)
            page.close()
        print("PASS 8 viewports + live sidebar clean", flush=True)

        # 2. Team-only delegated admin never sees forbidden tabs or fires 403 /clients or /reports/me
        page = browser.new_page(viewport={"width": 1440, "height": 900}, service_workers="block")
        page.route("**/*", respond)
        blocked_calls.clear()
        login_as(page, "admin", capabilities=["team"])
        page.get_by_text("Delegated Admin (team)").wait_for(timeout=10000)
        assert page.locator('a[href="/team"]').count() > 0
        assert page.locator('a[href="/clients"]').count() == 0
        assert page.locator('a[href="/analytics"]').count() == 0
        assert page.locator('a[href="/assistant"]').count() == 0
        login_as(page, "admin", capabilities=["team"], next_path="/analytics")
        page.get_by_text("Analytics Restricted").wait_for(timeout=10000)
        login_as(page, "admin", capabilities=["team"], next_path="/clients")
        page.get_by_text("Client Directory Restricted").wait_for(timeout=10000)
        assert not blocked_calls, f"Unexpected 403 calls by UI: {blocked_calls}"
        page.close()
        print("PASS delegated team-only admin isolation", flush=True)
        page = browser.new_page(service_workers="block")
        page.route("**/*", respond)
        login_as(page, "admin", capabilities=["projects"], next_path="/projects")
        page.get_by_text("No projects visible for your current view.").wait_for(timeout=10000)
        page.get_by_role("button", name="New Project", exact=True).click()
        page.get_by_label("Client ID").wait_for()
        assert not blocked_calls, blocked_calls
        page.close()
        print("PASS projects-only admin skips restricted client lookup", flush=True)
        page = browser.new_page(service_workers="block")
        page.route("**/*", respond)
        login_as(page, "admin", capabilities=["messages"], next_path="/inbox")
        page.get_by_text("Notifications (1 unread)", exact=True).wait_for(timeout=10000)
        assert not blocked_calls, blocked_calls
        page.close()
        print("PASS notifications without project directory access", flush=True)

        # 3. Live client visiting / or restricted /clients renders isolated PortalView (never DemoScopeGate)
        page = browser.new_page(viewport={"width": 1280, "height": 880}, service_workers="block")
        page.route("**/*", respond)
        login_as(page, "client")
        page.get_by_text("Authorized Client Portal").wait_for(timeout=10000)
        assert page.locator('a[href="/assistant"]').count() == 0
        page.locator('a[href="/"]').first.click()
        page.wait_for_url("**/", timeout=10000)
        page.get_by_text("Authorized Client Portal").wait_for(timeout=10000)
        assert page.get_by_text("Preview feature disabled").count() == 0
        for route in ("/interactions", "/commitments"):
            login_as(page, "client", next_path=route)
            page.get_by_text("Restricted to staff accounts").wait_for(timeout=10000)
            page.get_by_text("Authorized Client Portal").wait_for(timeout=10000)
        login_as(page, "client", next_path="/clients")
        page.get_by_text("Restricted to staff accounts").wait_for(timeout=10000)
        page.get_by_text("Authorized Client Portal").wait_for(timeout=10000)
        # Interactive Refresh button & Sign out button work cleanly
        page.get_by_role("button", name="Refresh").click()
        page.get_by_role("button", name="Sign out").first.click()
        page.wait_for_url(BASE + "/login", timeout=10000)
        page.close()
        print("PASS live client portal routing, isolation, refresh & sign out", flush=True)

        browser.close()


if __name__ == "__main__":
    server = Popen(
        ["node", "node_modules/next/dist/bin/next", "start", "-H", "127.0.0.1", "-p", "35189"],
        cwd=ROOT,
        env={**os.environ, "NEXT_TELEMETRY_DISABLED": "1"},
    )
    try:
        for _ in range(60):
            if server.poll() is not None:
                raise RuntimeError("Local server stopped")
            try:
                with urlopen(BASE + "/login", timeout=3):
                    break
            except OSError:
                sleep(0.5)
        run()
    finally:
        server.terminate()
        server.wait(timeout=15)
