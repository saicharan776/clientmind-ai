import asyncio
from unittest.mock import AsyncMock, Mock
from types import SimpleNamespace
import pytest

from app.services import delivery


@pytest.mark.parametrize("outcome", ["sent","retry","skipped","empty"])
def test_lease_acknowledgement(monkeypatch,outcome):
    db=Mock()
    job={"id":"event","lease":"new","key":"unique"}
    if outcome=="skipped":
        job={"skipped":True}
    if outcome=="empty":
        job=None
    db.rpc.return_value.execute.side_effect=[SimpleNamespace(data=job),SimpleNamespace(data=True)]
    send=AsyncMock(return_value="provider-ref")
    if outcome=="retry":
        send.side_effect=TimeoutError()
    monkeypatch.setattr(delivery,"deliver",send)
    assert asyncio.run(delivery.dispatch_one(db,object(),"message_email"))==(job is not None)
    if outcome in ("empty","skipped"):
        send.assert_not_called()
        assert db.rpc.call_count==1
    else:
        db.rpc.assert_called_with("finish_delivery",dict(p_id="event",p_lease="new",
            p_ref="provider-ref" if outcome=="sent" else None))


def test_staging_never_emails_unlisted_addresses():
    settings=SimpleNamespace(APP_ENV="staging",INVITE_ORIGIN="https://example.org",QA_EMAIL_ALLOWLIST="")
    with pytest.raises(ValueError,match="allowlist"):
        asyncio.run(delivery.deliver(settings,"message_email",{"email":"other@example.org"}))


def test_memory_worker_scopes_and_reuses_document_identity(monkeypatch):
    retain=AsyncMock(return_value=SimpleNamespace(success=True))
    monkeypatch.setattr(delivery,"HindsightCloudGateway",lambda _:SimpleNamespace(retain=retain))
    data=dict(bank="biz_1",interaction="1",project="2",client="3",audience="internal",
              content="Test",occurred="2026-01-01T12:00:00+00:00")
    assert asyncio.run(delivery.deliver(None,"project_memory",data))=="interaction-1"
    assert retain.call_args.kwargs["tags"]==["client:3","project:2","audience:internal"]
    assert retain.call_args.kwargs["bank_id"]=="biz_1"



def test_worker_recovers_from_queue_error_and_restarts(monkeypatch):
    import supabase
    settings = SimpleNamespace(SUPABASE_URL="qa", SUPABASE_SERVICE_ROLE_KEY="fixture",
                               BREVO_API_KEY="fixture", INVITE_SENDER="qa@example.org",
                               hindsight_configured=True)
    monkeypatch.setattr(supabase, "create_client", lambda *_: object())
    dispatch = AsyncMock(side_effect=[RuntimeError(), False, True, False, False, False])
    monkeypatch.setattr(delivery, "dispatch_one", dispatch)
    sleep = AsyncMock(side_effect=[None, asyncio.CancelledError(), asyncio.CancelledError()])
    monkeypatch.setattr(delivery.asyncio, "sleep", sleep)
    for _ in range(2):
        with pytest.raises(asyncio.CancelledError):
            asyncio.run(delivery.run_workers(settings))
    assert [c.args[-1] for c in dispatch.await_args_list] == ["message_email", "project_memory"] * 3
    assert [c.args[0] for c in sleep.await_args_list] == [15, 1, 15]
