"""Synthetic UI tests. No provider or external request is allowed."""
from browser_qa_extended import BASE, ROOT, USER, session, respond, login_as
from playwright.sync_api import sync_playwright
from subprocess import Popen
from urllib.parse import urlsplit
from urllib.request import urlopen
from time import sleep

def run():
    apps = [dict(id=str(i), requested_name=name, applicant_name="QA Founder",
                 submitted_at="2026-12-01T00:00:00Z", state="pending")
            for i,name in enumerate(["North QA","South QA"])]
    calls=[]
    activations=[]
    def route(r):
        path=urlsplit(r.request.url).path
        if path.endswith("/activations/accept") and r.request.method=="POST":
            activations.append(r.request.post_data_json)
            owner=dict(business_id=USER["id"], business_name="QA Studio",
                       role="owner", access_kind="admin", is_founder=True, status="active", capabilities=[])
            session.update(active_workspace=owner, memberships=[owner], has_activation_pending=False,
                           recommended_destination="/")
            return r.fulfill(json=owner,headers={"Access-Control-Allow-Origin":BASE,
                "Access-Control-Allow-Credentials":"true"})
        if "/platform/" not in path or "/api/v1/" not in path or r.request.method=="OPTIONS":
            return respond(r)
        calls.append(path)
        headers={"Access-Control-Allow-Origin":BASE,"Access-Control-Allow-Credentials":"true"}
        if path.endswith("/decision"):
            app=apps[int(path.split("/")[-2])]
            body=r.request.post_data_json
            if body["decision"]=="approve":
                app.update(state="approved",business_id="qa",company_lifecycle_state="activation_pending")
                return r.fulfill(json=dict(app,activation_token="fixture-token"),headers=headers)
            assert body["reason"]=="More details needed"
            app.update(state="rejected")
            return r.fulfill(json=app,headers=headers)
        if "/activation/" in path:
            return r.fulfill(json={"message":"OK","activation_token":"new-token" if path.endswith("resend") else None},headers=headers)
        state=r.request.url.split("?state=")[-1] if "?state=" in r.request.url else None
        return r.fulfill(json=[a for a in apps if not state or a["state"]==state],headers=headers)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel="chrome",headless=True)
        def open_login(ceo,mfa):
            page=browser.new_page(service_workers="block")
            page.add_init_script("""Object.defineProperty(navigator, 'clipboard', {
              value: {writeText: async text => { window.qaCopy = text }}
            })""")
            page.set_default_timeout(12000)
            page.route("**/*",route)
            session.update(user=USER,memberships=[],active_workspace=None,is_platform_ceo=ceo,
                account_state="active",mfa_verified=mfa,aal="aal2" if mfa else "aal1")
            page.goto(BASE+"/login")
            page.get_by_role("link",name="Platform administrator sign-in").click()
            page.get_by_role("heading",name="Company approvals").wait_for()
            page.locator("#login-email").fill(USER["email"])
            page.locator("#login-password").fill("Offline-fixture-12!")
            page.get_by_role("button",name="Review company requests").click()
            return page
        p=open_login(False,False)
        p.get_by_text("Company approvals require",exact=False).wait_for()
        assert not calls
        p.close()
        print("PASS non-admin denied",flush=True)
        for mode in ("new", "returning", "duplicate"):
            page=browser.new_page(service_workers="block")
            page.set_default_timeout(20000)
            submissions=[]
            def registration(r):
                path=urlsplit(r.request.url).path
                if r.request.method!="POST" or not path.endswith(("/auth/register","/applications/companies")):
                    return respond(r)
                headers={"Access-Control-Allow-Origin":BASE,"Access-Control-Allow-Credentials":"true"}
                if path.endswith("/auth/register"):
                    if mode=="duplicate":
                        return r.fulfill(status=409,json={"detail":"Sign in with your existing password."},headers=headers)
                    return r.fulfill(status=201,json={"requires_email_confirmation":True,"user":USER},headers=headers)
                submissions.append((r.request.post_data_json, bool(r.request.headers.get("authorization"))))
                return r.fulfill(status=201,json={"state":"pending"},headers=headers)
            page.route("**/*",registration)
            page.goto(BASE+"/register")
            page.get_by_label("Work Email").fill(USER["email"])
            page.get_by_label("Company Name",exact=True).fill("Additional QA")
            if mode=="returning":
                page.get_by_role("button",name="Existing account").click()
            else:
                page.get_by_label("Applicant Full Name").fill("Test Founder")
                page.locator("#register-password").fill("Fixture-only-123!")
                page.get_by_label("Confirm Password").fill("Fixture-only-123!")
                page.get_by_role("button",name="Submit Company Application").click()
                if mode=="duplicate":
                    page.get_by_text("Sign in with your existing password.",exact=True).wait_for()
                    assert page.locator("#register-password").input_value()==""
            if mode=="new":
                page.get_by_text("Company application submitted",exact=False).wait_for()
                assert not submissions
            else:
                assert page.get_by_label("Company Name",exact=True).input_value()=="Additional QA"
                page.get_by_label("Existing password").fill("Fixture-only-123!")
                page.get_by_role("button",name="Sign in and submit application").click()
                page.wait_for_url(BASE+"/applications")
                assert len(submissions)==1 and submissions[0][1]
                payload=submissions[0][0]
                assert payload["company_name"]=="Additional QA" and "password" not in payload
            page.close()
            print("PASS registration",mode,flush=True)
        p=browser.new_page(service_workers="block")
        p.set_default_timeout(15000)
        p.route("**/*",route)
        p.goto(BASE+"/?code=fixture-code")
        p.wait_for_url(BASE+"/login?confirmed=1")
        p.get_by_text("Sign in with your registration email",exact=False).wait_for()
        session.update(user=USER, memberships=[], active_workspace=None, is_platform_ceo=False,
                       has_activation_pending=True, recommended_destination="/applications")
        p.goto(BASE+"/activate#act.synthetic-fixture")
        p.get_by_label("Founder email").fill(USER["email"])
        assert p.url==BASE+"/activate"
        p.get_by_label("Password",exact=True).fill("Offline-fixture-12!")
        p.get_by_role("button",name="Sign in as Founder").click()
        with p.expect_request(lambda req: req.url.endswith("/activations/accept") and req.method=="POST") as activation:
            p.get_by_role("button",name="Activate Company Workspace").click()
        assert activation.value.post_data_json=={"token":"act.synthetic-fixture"}
        p.wait_for_url(BASE+"/")
        p.locator('[aria-label="Sign out"]').click()
        p.wait_for_url(BASE+"/login")
        login_as(p,"owner")
        p.locator('[aria-label="Sign out"]').click()
        p.wait_for_url(BASE+"/login")
        p.goto(BASE+"/activate#act.synthetic-fixture")
        p.get_by_label("Founder email").fill(USER["email"])
        p.get_by_label("Password",exact=True).fill("Offline-fixture-12!")
        p.get_by_role("button",name="Sign in as Founder").click()
        p.wait_for_url(BASE+"/")
        assert len(activations)==1
        p.close()
        print("PASS logout, returning owner sign-in and consumed link without token replay",flush=True)
        print("PASS signup redirect and founder activation across login",flush=True)
        p=open_login(True,False)
        p.get_by_text("Verify platform access").wait_for()
        assert not calls
        p.close()
        print("PASS MFA required before queue",flush=True)
        p=open_login(True,True)
        def click(name):
            p.get_by_role("button",name=name,exact=True).first.click()
        click("Approve")
        p.get_by_text("fixture-token",exact=True).wait_for()
        click("Copy activation token")
        p.get_by_text("Activation token copied.",exact=True).first.wait_for()
        assert p.evaluate("window.qaCopy") == "fixture-token"
        click("Dismiss token")
        click("Reject")
        p.get_by_label("Rejection Reason").fill("More details needed")
        click("Reject Application")
        p.get_by_text("No pending company applications").wait_for()
        for label in ["rejected","withdrawn","all","pending","approved"]:
            click(label)
            if label == "withdrawn" or label == "pending":
                p.get_by_text("No "+label+" company applications").wait_for()
            else:
                p.get_by_text("South QA" if label=="rejected" else "North QA",exact=True).first.wait_for()
        click("Resend Activation")
        p.get_by_text("new-token",exact=True).wait_for()
        with p.expect_response(lambda res: res.url.endswith("/activation/revoke")):
            click("Revoke Link")
        p.get_by_role("heading",name="North QA",exact=True).wait_for()
        assert any(path.endswith("/activation/revoke") for path in calls)
        assert not p.get_by_text("new-token",exact=True).count()
        assert [a["state"] for a in apps]==["approved","rejected"]
        print("PASS approval, rejection, filters, activation reissue and revocation",flush=True)
        browser.close()

if __name__=="__main__":
    server=Popen(["node","node_modules/next/dist/bin/next","start","-H","127.0.0.1","-p","35189"],cwd=ROOT)
    try:
        for _ in range(60):
            if server.poll() is not None: raise RuntimeError("Server stopped")
            try:
                with urlopen(BASE+"/login",timeout=3):break
            except OSError:sleep(.5)
        run()
    finally:
        server.terminate()
        server.wait(timeout=15)
