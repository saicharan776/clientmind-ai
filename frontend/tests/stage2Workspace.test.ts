import test from "node:test";
import assert from "node:assert/strict";

import {
  ApiError,
  configureApiAuthAdapter,
  resetApiAuthAdapterForTests,
} from "@/lib/api/client";
import {
  archiveClientApi,
  createClientApi,
  fetchDashboardOverview,
  filterLiveClients,
  getClientApi,
  listClientsApi,
  sanitizeClientCreatePayload,
  sanitizeClientUpdatePayload,
  updateClientApi,
} from "@/lib/api/workspace";
import type {
  ClientArchiveResponse,
  ClientResponse,
  DashboardOverviewResponse,
} from "@/types/api";

function makeClient(overrides: Partial<ClientResponse> = {}): ClientResponse {
  return {
    id: "11111111-1111-4111-8111-111111111111",
    business_id: "biz-1",
    name: "Elena Rostova",
    company_name: "Northstar Architecture",
    email: "elena@northstar.example",
    phone: "+1-555-0101",
    industry: "Architecture",
    status: "active",
    portal_user_id: null,
    notes: "Staff-only internal context",
    deleted_at: null,
    created_by: "user-owner",
    created_at: "2026-12-01T10:00:00Z",
    updated_at: "2026-12-02T12:00:00Z",
    ...overrides,
  };
}

function setupAuth(token = "jwt-owner-1", businessId = "biz-1") {
  resetApiAuthAdapterForTests();
  configureApiAuthAdapter({
    getAccessToken: () => token,
    refreshAccessToken: async () => "jwt-refreshed-2",
    getBusinessId: () => businessId,
  });
}

test("fetchDashboardOverview requests GET /dashboard/overview with tenant headers", async () => {
  setupAuth("jwt-emp-1", "biz-alpha");

  let requestedUrl = "";
  let requestedAuth: string | null = null;
  let requestedBiz: string | null = null;

  const mockOverview: DashboardOverviewResponse = {
    business_id: "biz-alpha",
    role: "employee",
    hindsight_bank_id: "biz_biz-alpha",
    bank_status: "ready",
    clients: { total: 2, active: 2, inactive: 0, archived: 0 },
    recent_interactions_count: 1,
    recent_interactions: [
      {
        id: "int-1",
        client_id: "cli-1",
        source_type: "manual",
        channel: "meeting",
        title: "Kickoff alignment",
        occurred_at: "2026-12-10T09:00:00Z",
      },
    ],
    pending_commitments_count: 1,
    awaiting_approval_count: 1,
    upcoming_commitments: [
      {
        id: "com-1",
        client_id: "cli-1",
        title: "Send revised timeline",
        commitment_type: "follow_up",
        status: "pending",
        requires_approval: true,
        due_date: "2026-12-20",
      },
    ],
    memory: {
      total_events: 4,
      retained: 2,
      recalled: 1,
      reflected: 1,
      failed: 0,
      recent: [],
    },
  };

  const mockFetch: typeof fetch = async (input, init) => {
    requestedUrl = String(input);
    const headers = new Headers(init?.headers);
    requestedAuth = headers.get("Authorization");
    requestedBiz = headers.get("X-Business-Id");
    return new Response(JSON.stringify(mockOverview), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  };

  const overview = await fetchDashboardOverview(mockFetch);
  assert.match(requestedUrl, /\/api\/v1\/dashboard\/overview$/);
  assert.equal(requestedAuth, "Bearer jwt-emp-1");
  assert.equal(requestedBiz, "biz-alpha");
  assert.equal(overview.role, "employee");
  assert.equal(overview.clients.active, 2);
  assert.equal(overview.awaiting_approval_count, 1);
});

test("sanitizeClientCreatePayload and sanitizeClientUpdatePayload strip unsupported fields and block archived status", () => {
  const createPayload = sanitizeClientCreatePayload({
    name: "  Maya Lin ",
    companyName: "  Studio Lin  ",
    email: "  ",
    phone: "+1-555-0199",
    industry: "Design",
    notes: "  Prefers weekly summaries ",
    status: "archived",
  });

  assert.deepEqual(createPayload, {
    name: "Maya Lin",
    company_name: "Studio Lin",
    email: null,
    phone: "+1-555-0199",
    industry: "Design",
    notes: "Prefers weekly summaries",
  });
  assert.equal("budgetDisplay" in createPayload, false);
  assert.equal("status" in createPayload, false);

  const updateFromArchived = sanitizeClientUpdatePayload({
    name: "Maya Lin",
    status: "archived",
  });
  assert.equal(updateFromArchived.status, "active");

  const updateInactive = sanitizeClientUpdatePayload({
    name: "Maya Lin",
    status: "inactive",
  });
  assert.equal(updateInactive.status, "inactive");
});

test("listClientsApi, getClientApi, createClientApi, updateClientApi, and archiveClientApi call exact Stage 2 routes", async () => {
  setupAuth("jwt-owner-1", "biz-1");

  const calls: Array<{ url: string; method: string; body: string | null }> = [];
  const sample = makeClient();

  const mockFetch: typeof fetch = async (input, init) => {
    const url = String(input);
    const method = (init?.method ?? "GET").toUpperCase();
    const body = typeof init?.body === "string" ? init.body : null;
    calls.push({ url, method, body });

    if (method === "GET" && url.endsWith("/api/v1/clients")) {
      return new Response(JSON.stringify([sample]), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    if (method === "POST" && url.endsWith("/api/v1/clients")) {
      return new Response(JSON.stringify(sample), {
        status: 201,
        headers: { "Content-Type": "application/json" },
      });
    }
    if (method === "GET" && url.endsWith(`/api/v1/clients/${sample.id}`)) {
      return new Response(JSON.stringify(sample), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    if (method === "PATCH" && url.endsWith(`/api/v1/clients/${sample.id}`)) {
      return new Response(
        JSON.stringify({ ...sample, status: "inactive", notes: "Paused Q1" }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    }
    if (method === "DELETE" && url.endsWith(`/api/v1/clients/${sample.id}`)) {
      const archived: ClientArchiveResponse = {
        id: sample.id,
        business_id: "biz-1",
        status: "archived",
        deleted_at: "2026-12-17T10:00:00Z",
      };
      return new Response(JSON.stringify(archived), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }

    return new Response("unexpected", { status: 500 });
  };

  const listed = await listClientsApi(mockFetch);
  assert.equal(listed.length, 1);

  const created = await createClientApi(
    { name: "Elena Rostova", companyName: "Northstar Architecture" },
    mockFetch
  );
  assert.equal(created.id, sample.id);

  const fetched = await getClientApi(sample.id, mockFetch);
  assert.equal(fetched.name, "Elena Rostova");

  const updated = await updateClientApi(
    sample.id,
    { name: "Elena Rostova", status: "inactive", notes: "Paused Q1" },
    mockFetch
  );
  assert.equal(updated.status, "inactive");
  assert.equal(updated.notes, "Paused Q1");

  const archived = await archiveClientApi(sample.id, mockFetch);
  assert.equal(archived.status, "archived");
  assert.equal(archived.id, sample.id);

  assert.equal(calls.length, 5);
  assert.equal(calls[1].method, "POST");
  assert.deepEqual(JSON.parse(calls[1].body || "{}"), {
    name: "Elena Rostova",
    company_name: "Northstar Architecture",
    email: null,
    phone: null,
    industry: null,
    notes: null,
  });
  assert.equal(calls[3].method, "PATCH");
  assert.equal(JSON.parse(calls[3].body || "{}").status, "inactive");
  assert.equal(calls[4].method, "DELETE");
});

test("filterLiveClients excludes archived clients and filters active/inactive/search cleanly", () => {
  const clients: ClientResponse[] = [
    makeClient({ id: "c1", name: "Active Alpha", status: "active", industry: "FinTech" }),
    makeClient({ id: "c2", name: "Inactive Beta", status: "inactive", company_name: "Beta Labs" }),
    makeClient({ id: "c3", name: "Archived Gamma", status: "archived", deleted_at: "2026-12-10T00:00:00Z" }),
  ];

  const allVisible = filterLiveClients(clients, "", "all");
  assert.deepEqual(
    allVisible.map((c) => c.id),
    ["c1", "c2"]
  );

  const onlyActive = filterLiveClients(clients, "", "active");
  assert.deepEqual(
    onlyActive.map((c) => c.id),
    ["c1"]
  );

  const onlyInactive = filterLiveClients(clients, "labs", "inactive");
  assert.deepEqual(
    onlyInactive.map((c) => c.id),
    ["c2"]
  );

  const searchArchived = filterLiveClients(clients, "gamma", "all");
  assert.equal(searchArchived.length, 0);
});

test("workspace API propagates backend RBAC 403/404/422 failures without silent fallback", async () => {
  setupAuth("jwt-emp-unassigned", "biz-1");

  const forbiddenFetch: typeof fetch = async () =>
    new Response(JSON.stringify({ detail: "Employee is not assigned to this client" }), {
      status: 403,
      headers: { "Content-Type": "application/json" },
    });

  await assert.rejects(
    () => getClientApi("unassigned-client-id", forbiddenFetch),
    (err: unknown) =>
      err instanceof ApiError &&
      err.status === 403 &&
      err.message === "Employee is not assigned to this client"
  );

  await assert.rejects(
    () => archiveClientApi("assigned-client-id", forbiddenFetch),
    (err: unknown) => err instanceof ApiError && err.status === 403
  );

  const notFoundFetch: typeof fetch = async () =>
    new Response(JSON.stringify({ detail: "Client not found" }), {
      status: 404,
      headers: { "Content-Type": "application/json" },
    });

  await assert.rejects(
    () => getClientApi("missing-id", notFoundFetch),
    (err: unknown) => err instanceof ApiError && err.status === 404
  );
});

test("workspace API refreshes once on 401 and retries", async () => {
  resetApiAuthAdapterForTests();
  let currentToken = "expired-jwt";
  let refreshCount = 0;

  configureApiAuthAdapter({
    getAccessToken: () => currentToken,
    refreshAccessToken: async () => {
      refreshCount += 1;
      currentToken = "fresh-jwt";
      return currentToken;
    },
    getBusinessId: () => "biz-1",
  });

  const tokensSent: Array<string | null> = [];
  const mockFetch: typeof fetch = async (_input, init) => {
    const authHeader = new Headers(init?.headers).get("Authorization");
    tokensSent.push(authHeader);
    if (tokensSent.length === 1) {
      return new Response(JSON.stringify({ detail: "Token expired" }), {
        status: 401,
        headers: { "Content-Type": "application/json" },
      });
    }
    return new Response(JSON.stringify([]), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  };

  const result = await listClientsApi(mockFetch);
  assert.deepEqual(result, []);
  assert.equal(refreshCount, 1);
  assert.deepEqual(tokensSent, ["Bearer expired-jwt", "Bearer fresh-jwt"]);
});
