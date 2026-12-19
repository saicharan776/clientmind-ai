from io import BytesIO
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from docx import Document
from fastapi import HTTPException
from pypdf import PdfWriter

from app.api.v1.activity import extract, Scope, activity, Entry, Task, sync
from tests.fakes import register_and_approve_workspace
from tests.test_memory import memory_env, _headers


@pytest.mark.parametrize("kind,data", [
    ("exe", b"data"), ("txt", b"\x00bad"), ("docx", b"bad"),
    ("pdf", b"bad"), ("txt", b"a"*20001), ("txt", b"  ")
])
def test_invalid_documents(kind, data):
    with pytest.raises(HTTPException) as exc:
        extract(kind, data)
    assert exc.value.status_code == 422


def test_documents():
    assert extract("txt", b"  Confirm price ") == "Confirm price"
    doc = Document()
    doc.add_paragraph("Budget agreed")
    out = BytesIO()
    doc.save(out)
    assert extract("docx", out.getvalue()) == "Budget agreed"
    writer = PdfWriter()
    writer.add_blank_page(100, 100)
    out = BytesIO()
    writer.write(out)
    with pytest.raises(HTTPException):
        extract("pdf", out.getvalue())


def test_portal_view_and_writes():
    repo = MagicMock()
    ctx = SimpleNamespace(role="client", business_id=uuid4(), user_id=uuid4())
    scope = Scope(SimpleNamespace(id=uuid4()), ctx, repo)
    table = repo._db.table.return_value
    query = table.select.return_value
    query.eq.return_value = query
    query.order.return_value.order.return_value.range.return_value.execute.return_value.data = [
        dict(id="one", title="Approved", created_by="internal", storage_path="private")]
    view = activity(scope)
    assert set(view) == {"interactions", "commitments", "documents"}
    query.eq.assert_any_call("extraction_status", "verified")
    assert view["documents"] == [{"id": "one"}]
    assert view["interactions"] == [dict(id="one", title="Approved")]
    for field, value in {**scope.keys, "is_shared_with_client": True}.items():
        query.eq.assert_any_call(field, value)
    with pytest.raises(HTTPException):
        scope.insert("interactions", content="private")


def test_activity_flow(memory_env):
    http, auth, repo, gateway = memory_env
    reg = register_and_approve_workspace(http, auth, repo, email="test@studio.ai",
        password="TestPass123!", full_name="Test Owner", business_name="Studio")
    headers = _headers(reg["access_token"], reg["workspace"]["business_id"])
    cid = http.post("/api/v1/clients", headers=headers, json={"name":"Test"}).json()["id"]
    path = "/api/v1/clients/" + cid
    assert http.get(path + "/activity").status_code in (401,403)
    assert http.get("/api/v1/clients/"+str(uuid4())+"/activity", headers=headers).status_code == 403
    assert http.post(path+"/interactions", headers=headers, json={"content":"  "}).status_code == 422
    repo._db = MagicMock()
    table = repo._db.table.return_value
    table.select.return_value.eq.return_value.eq.return_value.eq.return_value.limit.return_value.execute.return_value.data = []
    table.insert.return_value.execute.return_value.data = [{"extraction_status":"extracted"}]
    count = len(repo.memory_audits)
    res = http.post(path+"/documents", headers=headers, files={"file":("brief.txt", b"Blue")})
    assert res.status_code == 200
    storage = repo._db.storage
    storage.from_.assert_called_once_with("client-documents")
    upload_path, _, options = storage.from_.return_value.upload.call_args.args
    assert upload_path.startswith(reg["workspace"]["business_id"] + "/" + cid + "/")
    assert options == {"content-type": "text/plain"}
    assert len(repo.memory_audits) == count
    assert http.post("/api/v1/memory/retain", headers=headers,
        json=dict(client_id=cid, source_type="document", content="Blue")).status_code == 422
    row = dict(content="Green", channel="document", occurred_at="2026-01-01T00:00:00Z",
               id=str(uuid4()), is_shared_with_client=False, source_type="document")
    rpc = repo._db.rpc.return_value.execute.return_value
    rpc.data = [row]
    update = table.update.return_value
    update.eq.return_value = update
    update.execute.return_value.data = [{"hindsight_status":"retained"}]
    url = path+"/documents/"+str(uuid4())+"/approve"
    res = http.post(url, headers=headers, json={"content":"Green"})
    assert res.status_code == 200
    assert repo.memory_audits[0].operation == "retain"
    assert table.update.call_args.args[0]["hindsight_status"] == "retained"
    rpc.data = []
    assert http.post(url, headers=headers, json={"content":"Green"}).status_code == 409
    assert len(repo.memory_audits) == count+1


async def test_failed_delivery():
    s = MagicMock()
    s.query.return_value.eq.return_value.execute.return_value.data = [{"hindsight_status":"failed"}]
    await sync(s, {"id":"one"}, None)
    s.query.assert_called_once_with("interactions", {"hindsight_status":"failed"})


def test_reject_untrusted_fields():
    with pytest.raises(ValueError):
        Task(title="Call", assigned_to=uuid4())
    with pytest.raises(ValueError):
        Entry(content="Record", business_id=uuid4())


def test_workspace_preflight(memory_env):
    http, *_ = memory_env
    response = http.options("/api/v1/clients", headers={
        "Origin": "http://localhost:3000",
        "Access-Control-Request-Method": "PATCH",
        "Access-Control-Request-Headers": "authorization,content-type,x-business-id"
    })
    assert response.status_code == 200


def test_text_pdf():
    from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject
    writer = PdfWriter()
    page = writer.add_blank_page(300, 300)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"), NameObject("/BaseFont"): NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 30 100 Td (Approve design) Tj ET")
    page[NameObject("/Contents")] = stream
    out = BytesIO()
    writer.write(out)
    assert extract("pdf", out.getvalue()) == "Approve design"


def test_docx_table_order():
    doc = Document()
    doc.add_paragraph("Original")
    doc.add_table(rows=1, cols=1).cell(0, 0).text = "Blue"
    doc.add_paragraph("Corrected to green")
    out = BytesIO()
    doc.save(out)
    assert extract("docx", out.getvalue()).splitlines() == ["Original", "Blue", "Corrected to green"]
