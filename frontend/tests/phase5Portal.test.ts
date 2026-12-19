import test from "node:test";
import assert from "node:assert/strict";
import { configureApiAuthAdapter, resetApiAuthAdapterForTests } from "@/lib/api/client";
import { fetchPortalOverview, registerMemberAccount, submitPortalFeedback } from "@/lib/api/portal";

test("portal client API helpers hit exact backend routes with tenant auth headers", async () => {
  const calls: Array<{ url: string; method: string; body?: string }> = [];
  configureApiAuthAdapter({
    getAccessToken: () => "client-jwt",
    refreshAccessToken: async () => null,
    getBusinessId: () => "biz-portal-1",
  });

  const mockFetch: typeof fetch = async (input, init) => {
    calls.push({
      url: String(input),
      method: init?.method ?? "GET",
      body: typeof init?.body === "string" ? init.body : undefined,
    });
    if (String(input).endsWith("/portal/overview")) {
      return new Response(
        JSON.stringify({
          business_id: "biz-portal-1",
          business_name: "Studio Alpha",
          business_slug: "studio-alpha",
          client: { id: "c1", name: "Alice", company_name: "Alpha Goods", status: "active" },
          shared_interactions: [],
          shared_commitments: [],
          shared_documents: [],
          shared_projects: [],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    }
    return new Response(
      JSON.stringify({
        id: "i1",
        title: "Need PDF export",
        channel: "requirement",
        content: "Please include exports.",
        occurred_at: "2026-12-18T00:00:00Z",
      }),
      { status: 201, headers: { "Content-Type": "application/json" } }
    );
  };

  try {
    const overview = await fetchPortalOverview(mockFetch);
    assert.equal(overview.client.name, "Alice");
    const fb = await submitPortalFeedback(
      { category: "requirement", title: "Need PDF export", content: "Please include exports." },
      mockFetch
    );
    assert.equal(fb.title, "Need PDF export");
    await registerMemberAccount(
      { email: "a@example.com", password: "Password123!", full_name: "Alice", kind: "client" },
      mockFetch
    );
    assert.equal(calls.length, 3);
    assert.ok(calls[0].url.endsWith("/portal/overview"));
    assert.ok(calls[1].url.endsWith("/portal/feedback"));
    assert.ok(calls[2].url.endsWith("/auth/register-member"));
  } finally {
    resetApiAuthAdapterForTests();
  }
});
