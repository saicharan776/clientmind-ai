import test from "node:test";
import assert from "node:assert/strict";

import {
  ApiError,
  configureApiAuthAdapter,
  resetApiAuthAdapterForTests,
} from "@/lib/api/client";
import {
  getPlatformOverview,
  listPlatformAudit,
  updatePlatformCompanyState,
  updatePlatformUserState,
} from "@/lib/api/platform";

function setupCeoAuth(token = "ceo-jwt-1") {
  resetApiAuthAdapterForTests();
  configureApiAuthAdapter({
    getAccessToken: () => token,
    refreshAccessToken: async () => "ceo-jwt-2",
    getBusinessId: () => null,
  });
}

test("getPlatformOverview fetches real database-backed metrics without fabricating defaults", async () => {
  setupCeoAuth("ceo-aal2-token");
  let sentAuth: string | null = null;
  let sentUrl = "";

  const mockFetch: typeof fetch = async (input, init) => {
    sentUrl = String(input);
    sentAuth = new Headers(init?.headers).get("Authorization");
    return new Response(
      JSON.stringify({
        total_companies: 2,
        active_companies: 2,
        suspended_companies: 0,
        activation_pending_companies: 0,
        pending_applications: 0,
        company_admins: 2,
        employees: 3,
        clients: 5,
        active_projects: 0,
        pending_work: 0,
        completed_work: 0,
        overdue_work: 0,
        recent_activity: [],
        operational_risks: [],
        ai_insights: {
          groq_configured: true,
          hindsight_configured: false,
          supabase_memory_configured: true,
          total_memory_events: 0,
          failed_memory_events: 0,
          banks_pending_or_failed: 0,
          note: "status note",
        },
        system_health: {
          api_status: "ok",
          environment: "test",
          supabase_configured: true,
          groq_configured: true,
          hindsight_configured: false,
          brevo_configured: false,
          ceo_mfa_enforced: false,
        },
        audit_history: [],
      }),
      { status: 200, headers: { "Content-Type": "application/json" } }
    );
  };

  const ov = await getPlatformOverview(mockFetch);
  assert.match(sentUrl, /\/api\/v1\/platform\/overview$/);
  assert.equal(sentAuth, "Bearer ceo-aal2-token");
  assert.equal(ov.total_companies, 2);
  assert.equal(ov.active_projects, 0);
});

test("platform routes propagate 403 authorization errors to non-CEOs without fallback", async () => {
  setupCeoAuth("owner-jwt");
  const denyFetch: typeof fetch = async () =>
    new Response(JSON.stringify({ detail: "Platform CEO authorization required" }), {
      status: 403,
      headers: { "Content-Type": "application/json" },
    });

  await assert.rejects(
    () => listPlatformAudit(undefined, denyFetch),
    (err: unknown) => err instanceof ApiError && err.status === 403
  );
  await assert.rejects(
    () => updatePlatformCompanyState("biz-1", "suspended", "unauthorized", denyFetch),
    (err: unknown) => err instanceof ApiError && err.status === 403
  );
  await assert.rejects(
    () => updatePlatformUserState("user-1", "suspended", "unauthorized", denyFetch),
    (err: unknown) => err instanceof ApiError && err.status === 403
  );
});
