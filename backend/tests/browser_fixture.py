"""Loopback-only integration fixture. Never mount in the deployed application."""
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import MagicMock
from uuid import uuid4

import httpx
from fastapi import Request, Response
from fastapi.responses import HTMLResponse

from app.api import deps
from app.api.v1 import activity
from app.core.config import Settings, get_settings
from app.main import create_application
from tests.fakes import FakeHindsightGateway, InMemoryAuthGateway, InMemoryWorkspaceRepository, TEST_JWT_SECRET


class Query:
    def __init__(self, rows):
        self.rows, self.filters, self.sorts = rows, [], []
        self.window, self.patch, self.add = slice(None), None, None

    def select(self, *args, **kwargs):
        return self

    def insert(self, body):
        self.add = body
        return self

    def update(self, body):
        self.patch = body
        return self

    def eq(self, name, val):
        return self.in_(name, [val])

    def in_(self, name, values):
        self.filters.append((name, values))
        return self

    def order(self, name, desc=False, **kwargs):
        self.sorts.append((name, desc))
        return self

    def range(self, start, end):
        self.window = slice(start, end+1)
        return self

    def limit(self, n):
        return self.range(0, n-1)

    def execute(self):
        if self.add:
            now = datetime.now(timezone.utc).isoformat()
            row = dict(id=str(uuid4()), created_at=now, occurred_at=now, status="pending",
                       requires_approval=False, is_shared_with_client=False)
            row.update(self.add)
            self.rows.append(row)
            return NS(data=[row])
        rows = [r for r in self.rows if all(r.get(k) in values for k, values in self.filters)]
        for name, desc in reversed(self.sorts):
            rows.sort(key=lambda r: r.get(name) or "z", reverse=desc)
        for row in rows:
            if self.patch:
                row.update(self.patch)
        return NS(data=rows[self.window], count=len(rows))


class TestDatabase:
    def __init__(self):
        self.tables = defaultdict(list)
        self.storage = MagicMock()

    def table(self, name):
        return Query(self.tables[name])

    def rpc(self, name, params):
        assert name == "approve_client_document"
        keys = dict(business_id=params["p_business"], client_id=params["p_client"])
        for doc in self.tables["documents"]:
            if (doc["id"] == params["p_doc"] and doc["extraction_status"] == "extracted"
                    and all(doc[k] == v for k, v in keys.items())):
                row = self.table("interactions").insert(dict(**keys, content=params["p_content"],
                       channel="document", source_type="document", is_shared_with_client=params["p_share"])).execute().data[0]
                doc.update(extraction_status="verified", is_shared_with_client=params["p_share"], interaction_id=row["id"], extracted_text=row["content"])
                return NS(execute=lambda: NS(data=[row]))
        return NS(execute=lambda: NS(data=[]))


class LocalModel:
    calls = []

    def __init__(self, **kwargs):
        self.chat = NS(completions=self)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def create(self, messages, **kwargs):
        prompt = json.loads(messages[-1]["content"])
        self.calls.append(prompt)
        text = "Mock answer [1] " + prompt["evidence"][0]["text"] + " / Prior turns " + str(len(prompt["history"]))
        return NS(choices=[NS(message=NS(content=text))])


def fixture():
    app = create_application()
    auth, repo, memory = InMemoryAuthGateway(), InMemoryWorkspaceRepository(), FakeHindsightGateway()
    repo._db = TestDatabase()
    settings = Settings(_env_file=None, APP_ENV="test", SUPABASE_URL="https://example.supabase.co", SUPABASE_JWT_SECRET=TEST_JWT_SECRET,
                        GROQ_API_KEY="offline-mock-only")
    activity.AsyncGroq = LocalModel
    app.dependency_overrides.update({
        deps.get_workspace_repo: lambda: repo, deps.get_auth_gateway: lambda: auth,
        deps.get_optional_hindsight_gateway: lambda: memory, deps.get_hindsight_gateway: lambda: memory,
        get_settings: lambda: settings,
    })

    status = {"result": "starting"}

    @app.post("/fixture-status")
    async def update_status(request: Request):
        status["result"] = (await request.body()).decode()[:800]

    @app.get("/fixture-status")
    def read_status():
        return status

    @app.get("/fixture", response_class=HTMLResponse)
    def browser_test():
        return Path(__file__).with_name("browser.html").read_text(encoding="utf-8")

    @app.get("/{path:path}")
    async def frontend(path: str, request: Request):
        headers = {k:v for k,v in request.headers.items() if k in ("rsc","next-router-state-tree","next-router-prefetch","next-url","accept")}
        async with httpx.AsyncClient(trust_env=False, timeout=20) as client:
            response = await client.get("http://127.0.0.1:3321/"+path, params=request.query_params, headers=headers)
        return Response(response.content, status_code=response.status_code,
                        headers={"content-type":response.headers.get("content-type","text/plain")})
    return app


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(fixture(), host="127.0.0.1", port=3322, access_log=False)
