"""Test evidence selection without network calls."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from app.api.v1 import activity


@pytest.mark.parametrize("status", [402, 403])
def test_assistant_fallback_respects_authorization(monkeypatch, status):
    scope = MagicMock()
    scope.user = str(uuid4())
    scope.client.id = uuid4()
    rows = {
        "ai_sessions": [],
        "interactions": [{"id": "meeting", "content": "Use blue packaging."}],
        "commitments": [],
    }

    def query(name):
        q = MagicMock()
        q.eq.return_value = q.order.return_value = q.limit.return_value = q
        q.execute.return_value.data = rows[name]
        return q

    scope.query.side_effect = query
    scope.insert.side_effect = lambda table, **values: values
    monkeypatch.setattr(activity.MemoryService, "recall", AsyncMock(side_effect=HTTPException(status)))
    groq = MagicMock()
    chat = AsyncMock(return_value=SimpleNamespace(choices=[
        SimpleNamespace(message=SimpleNamespace(content="Blue [1]"))
    ]))
    groq.return_value.__aenter__.return_value.chat.completions.create = chat
    monkeypatch.setattr(activity, "AsyncGroq", groq)
    settings = SimpleNamespace(groq_configured=True, groq_api_key="unused", GROQ_API_KEY="unused", GROQ_MODEL="test")
    reply = activity.ask(activity.Question(query="Which color?"), scope, object(), settings)
    if status == 403:
        with pytest.raises(HTTPException) as exc:
            asyncio.run(reply)
        assert exc.value.status_code == 403
        chat.assert_not_called()
    else:
        result = asyncio.run(reply)["messages"][0]
        assert result["source"] == "workspace_only"
        assert result["evidence"][0]["id"] == "meeting"
        assert result["answer"] == "Blue [1]"
    scope.staff.assert_called_once()
