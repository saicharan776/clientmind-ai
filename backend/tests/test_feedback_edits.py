from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

from postgrest.exceptions import APIError
from app.database.supabase_client import SupabaseWorkspaceRepository


def test_rating_edit_updates_only_mutable_fields_for_same_client():
    repo = MagicMock()
    ctx = SimpleNamespace(role="client", business_id=uuid4(), user_id=uuid4())
    project, client = uuid4(), uuid4()
    repo._pg_require_project_access.return_value = {"client_id": client}
    table = repo._db.table.return_value
    table.insert.return_value.execute.side_effect = APIError({"code": "23505", "message": "duplicate"})
    q = table.update.return_value
    q.eq.return_value = q
    identity = dict(business_id=str(ctx.business_id), user_id=str(ctx.user_id),
                    project_id=str(project), client_id=str(client))
    q.execute.return_value.data = [dict(**identity, rating=4, comment="Revised",
                                       created_at="2026-12-19T12:00:00Z")]
    result = SupabaseWorkspaceRepository.submit_project_feedback(
        repo, ctx, project, 4, " Revised ", uuid4())
    assert result.rating == 4
    table.update.assert_called_once_with({"rating": 4, "comment": "Revised"})
    assert dict(call.args for call in q.eq.call_args_list) == identity
