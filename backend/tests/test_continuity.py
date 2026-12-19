from fastapi.testclient import TestClient

from app.api.v1 import activity
from tests.browser_fixture import LocalModel, fixture
from tests.fakes import register_and_approve_workspace


def test_offline_client_workflow(monkeypatch):
    monkeypatch.setattr(activity, "AsyncGroq", LocalModel)
    LocalModel.calls.clear()
    app = fixture()
    from app.api.deps import get_auth_gateway, get_workspace_repo
    auth = app.dependency_overrides[get_auth_gateway]()
    repo = app.dependency_overrides[get_workspace_repo]()
    with TestClient(app) as http:
        account = register_and_approve_workspace(
            http, auth, repo,
            email="offline@example.org", password="TestOwner123!", full_name="Test Owner",
            business_name="Mock Studio")
        http.headers["Authorization"] = "Bearer " + account["access_token"]
        http.headers["X-Business-Id"] = account["workspace"]["business_id"]

        def client(name):
            return "/api/v1/clients/" + http.post("/api/v1/clients", json={"name":name}).json()["id"]

        first, second = client("River"), client("Forest")
        file = {"file": ("brief.txt", b"Draft palette")}
        doc = http.post(first+"/documents", files=file).json()
        assert http.post(first+"/documents", files=file).status_code == 409
        assert http.post(second+"/documents", files=file).status_code == 200
        assert http.get(first+"/summary").json()["interactions"] == 0
        approve = first+"/documents/"+doc["id"]+"/approve"
        assert http.post(approve, json={"content":"Approved palette"}).json()["hindsight_status"] == "retained"
        assert http.post(approve, json={"content":"Approved palette"}).status_code == 409
        for path in [first, second]:
            assert http.post(path+"/interactions", json={"channel":"preference","content":"Blue palette"}).status_code == 200
        for path in [first, first, second]:
            assert http.post(path+"/ask", json={"query":"What palette?"}).status_code == 200
        assert [len(c["history"]) for c in LocalModel.calls] == [0, 1, 0]
        assert all(item["text"] != "Draft palette" for c in LocalModel.calls for item in c["evidence"])
        assert any(item["text"] == "Approved palette" for item in LocalModel.calls[0]["evidence"])
        for i in range(51):
            assert http.post(first+"/commitments", json={"title":str(i)}).status_code == 200
        totals = http.get(first+"/summary").json()
        assert totals["open"] == 51 and len(totals["upcoming"]) == 5
        assert totals["interactions"] == 2
        assert len(http.get(first+"/activity?page=1").json()["commitments"]) == 1
        assert http.get(second+"/summary").json()["open"] == 0
