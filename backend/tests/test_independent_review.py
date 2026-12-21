from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.api.deps import get_verified_active_user
from app.api.v1.projects import _check_publication
from app.core.config import Settings
from app.database.supabase_client import SupabaseWorkspaceRepository
from app.schemas.communication import NotificationResponse
from app.schemas.projects import ProjectResponse
from scripts.provision_ceo import binding_sql


def repository():
    repo = object.__new__(SupabaseWorkspaceRepository)
    repo._db = Mock()
    return repo


@pytest.mark.parametrize("iat", [None, 100])
def test_cutoff_requires_timestamp_after_actual_cutoff(iat):
    repo = Mock()
    repo.get_account_state.return_value = ("active", datetime.fromtimestamp(100.8, timezone.utc))
    with pytest.raises(HTTPException) as caught:
        get_verified_active_user(SimpleNamespace(user_id=uuid4(), issued_at=iat), repo)
    assert caught.value.status_code == 401


def test_company_missing_fails_closed():
    repo = repository()
    repo._db.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.return_value.data = []
    with pytest.raises(HTTPException) as caught:
        repo.get_company_lifecycle_state(uuid4())
    assert caught.value.status_code == 503


@pytest.mark.parametrize("held", [None, True, False])
def test_access_rows_required_and_scoped(held):
    repo = repository()
    uid, bid = str(uuid4()), str(uuid4())
    data = {
        "business_members": [dict(role="employee",status="active",businesses=dict(
            id=bid,name="Test",slug="test",bank_status="ready",hindsight_bank_id="test"))],
        "member_access": [] if held is None else [dict(business_id=bid,user_id=uid,base_role="employee",
                                                       access_kind="employee",held=held,job="general")],
        "company_state": [dict(business_id=bid,state="active")],
        "admin_grants": [],
    }
    if data["member_access"]:
        access = data["member_access"][0]
        access.update(company_state=data["company_state"][0], admin_grants=[])
        data["business_members"][0]["member_access"] = [access]
    q = repo._db.table.return_value
    q.select.return_value = q.eq.return_value = q
    q.execute.return_value.data = data["business_members"]
    assert bool(repo.list_user_memberships(uid)) == (held is False)
    repo._db.table.assert_called_once_with("business_members")
    q.eq.assert_any_call("user_id", uid)
    assert "admin_grants(capability)" in q.select.call_args.args[0]


def test_application_flags_scoped():
    repo = repository()
    uid = uuid4()
    q = repo._db.table.return_value
    q.select.return_value = q.eq.return_value = q.in_.return_value = q
    q.execute.return_value.data = [{"state":"pending"}, {"state":"approved", "company_state":[{"state":"active"}]}]
    assert repo.application_flags(uid) == (True, False)
    q.eq.assert_called_once_with("applicant", str(uid))
    q.execute.return_value.data = [{"state":"approved", "company_state":[{"state":"activation_pending"}]}]
    assert repo.application_flags(uid) == (False, True)


def test_project_redaction_and_publish_gate():
    project = ProjectResponse(id=uuid4(),business_id=uuid4(),client_id=uuid4(),title="Public",
                              proposed_by=uuid4(),state="active",version=1,
                              description="secret",decision_reason="secret",published_summary="Public")
    redacted = repository()._client_project(project)
    assert "secret" not in redacted.model_dump_json()
    assert redacted.proposed_by is None
    assert project.description == "secret"
    with pytest.raises(HTTPException):
        _check_publication(SimpleNamespace(role="employee", capabilities=["projects"]), True)


def test_notification_roundtrip_uses_database_body():
    repo = repository()
    prefs, notifications = Mock(), Mock()
    prefs.select.return_value.eq.return_value.limit.return_value.execute.return_value.data = []
    repo._db.table.side_effect = lambda name: {"notifications":notifications, "notification_preferences":prefs}.get(name, Mock())
    repo._pg_emit_notifications(business_id=uuid4(), recipient_ids=[uuid4()], event_id=5,
                                ntype="info", title="Hello", message="Test")
    row = notifications.insert.call_args.args[0]
    assert row["body"] == "Test" and "message" not in row
    assert NotificationResponse.model_validate(dict(row,created_at=datetime.now(timezone.utc))).message == "Test"


def test_operator_sql_and_mfa():
    assert Settings(APP_ENV="staging",CEO_REQUIRE_MFA=False).CEO_REQUIRE_MFA
    sql = binding_sql(uuid4(), "operator", "initial", False)
    assert "public.bind_platform_ceo" in sql and "public.events" in sql
    with pytest.raises(ValueError):
        binding_sql(uuid4(), "invalid label!", "initial", False)


def test_ambiguous_workspace_and_employee_publication():
    from app.api.deps import get_workspace_context
    from app.api.v1.activity import Scope
    repo = Mock()
    repo.list_user_memberships.return_value = [Mock(), Mock()]
    employee = SimpleNamespace(user_id=uuid4(),business_id=uuid4(),role="employee",access_kind="employee")
    with pytest.raises(HTTPException) as err:
        get_workspace_context(employee, repo, None)
    assert err.value.status_code == 400
    with pytest.raises(HTTPException) as err:
        Scope(SimpleNamespace(id=uuid4()),employee,repo).insert("interactions",is_shared_with_client=True)
    assert err.value.status_code == 403
    repo._db.table.assert_not_called()


def test_missing_account_state_and_removed_client_assignment():
    repo = repository()
    q = repo._db.table.return_value
    q.select.return_value = q.eq.return_value = q.limit.return_value = q
    q.execute.return_value.data = []
    with pytest.raises(HTTPException) as exc:
        repo.get_account_state(uuid4())
    assert exc.value.status_code == 503
    q.execute.return_value.data = [dict(client_id=str(uuid4()), state="active")]
    repo.get_client_for_context = Mock(return_value=None)
    repo._pg_is_active_project_staff = Mock(return_value=True)
    ctx = SimpleNamespace(user_id=uuid4(),business_id=uuid4(),role="employee",
                          is_founder=False,access_kind="employee")
    with pytest.raises(HTTPException) as exc:
        repo._pg_require_project_access(ctx,uuid4())
    assert exc.value.status_code == 403
