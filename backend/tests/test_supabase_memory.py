import asyncio
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

from app.api.deps import get_hindsight_gateway
from app.services.supabase_memory import SupabaseMemory, fact, keywords


def gateway(rows):
    repo = MagicMock()
    table = repo._db.table.return_value
    for op in ("insert", "update", "match", "eq", "select", "order", "filter", "limit", "range"):
        getattr(table, op).return_value = table
    table.execute.return_value = SimpleNamespace(data=rows, total=len(rows), count=len(rows))
    provider = get_hindsight_gateway(SimpleNamespace(), repo)
    assert isinstance(provider, SupabaseMemory)
    return provider, table


def test_portal_filter_is_applied_before_search_and_pagination():
    org, client = str(uuid4()), str(uuid4())
    provider, table = gateway([])
    tags = ["client:" + client, "portal_visible:true"]
    result = asyncio.run(provider.recall("biz_" + org, "Friday meetings", tags))
    assert not result.results
    table.match.assert_called_with({"business_id": org, "client_id": client})
    table.eq.assert_called_with("is_shared_with_client", True)
    table.filter.assert_called_once_with("content", "fts(english)", "friday | meetings")
    table.reset_mock()
    asyncio.run(provider.list_memories("biz_" + org, tags, 20, 40))
    table.eq.assert_called_with("is_shared_with_client", True)
    table.range.assert_called_once_with(40, 59)


def test_existing_interaction_is_not_duplicated():
    org, client, item = [str(uuid4()) for _ in range(3)]
    provider, table = gateway([{"id": item}])
    data = dict(business_id=org, client_id=client, persisted="true",
                interaction_id=item, category="decision")
    result = asyncio.run(provider.retain("biz_" + org, "Test", ["client:" + client], data))
    assert result.operation_id == item
    table.insert.assert_not_called()
    table.update.assert_called_once()
    table.match.assert_called_with({"business_id": org, "client_id": client})
    table.eq.assert_called_with("id", item)


def test_legacy_and_shared_notes_keep_source_but_not_internal_metadata():
    row = dict(channel="preference", content="Blue", source_type="manual",
               created_at=None, occurred_at=None, id="note")
    assert fact(row).metadata["category"] == "preference"
    row["memory_meta"] = {"tags": ["private"], "context": "Staff only"}
    public = fact(row, portal=True)
    assert public.context is None and public.tags == []
    assert public.metadata["interaction_id"] == "note"


def test_search_terms_are_bounded_and_do_not_include_query_operators():
    assert keywords("What is Friday & Friday | (blue)?") == ["friday", "blue"]
    assert len(keywords(" ".join("key"+str(i) for i in range(50)))) == 24


def test_semantic_ids_are_scoped_and_portal_never_queries_cloud():
    from unittest.mock import AsyncMock
    org, client, key = [str(uuid4()) for _ in range(3)]
    provider, table = gateway([])
    table.in_.return_value = table
    provider.cloud = AsyncMock()
    provider.cloud.recall.return_value = SimpleNamespace(results=[
        SimpleNamespace(metadata={"interaction_id": key}, text="untrusted summary")])
    tags = ["client:" + client]
    result = asyncio.run(provider.recall("biz_" + org, "design choice", tags))
    assert result.results == []
    table.in_.assert_called_once_with("id", [key])
    table.match.assert_called_with({"business_id": org, "client_id": client})
    asyncio.run(provider.recall("biz_" + org, "design choice", tags + ["portal_visible:true"]))
    assert provider.cloud.recall.await_count == 1


def test_index_failure_preserves_the_saved_note():
    from unittest.mock import AsyncMock
    org, client, key = [str(uuid4()) for _ in range(3)]
    provider, table = gateway([{"id": key}])
    provider.cloud = AsyncMock()
    provider.cloud.retain.side_effect = TimeoutError()
    data = dict(business_id=org, client_id=client, persisted="true",
                interaction_id=key, category="decision")
    result = asyncio.run(provider.retain("biz_" + org, "Test", ["client:" + client], data))
    assert result.success and not result.indexed and result.operation_id == key
    assert provider.cloud.retain.call_args.kwargs["metadata"] == {"interaction_id": key}
