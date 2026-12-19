import test from "node:test";
import assert from "node:assert/strict";

import { configureApiAuthAdapter, resetApiAuthAdapterForTests } from "@/lib/api/client";
import {
  acceptCompanyActivation,
  listMyApplications,
  submitCompanyApplication,
  withdrawMyApplication,
} from "@/lib/api/applications";
import {
  decidePlatformApplication,
  listPlatformApplications,
  resendCompanyActivation,
  revokeCompanyActivation,
} from "@/lib/api/platform";

function setupAuth(token = "jwt-user-1") {
  resetApiAuthAdapterForTests();
  configureApiAuthAdapter({
    getAccessToken: () => token,
    refreshAccessToken: async () => token,
    getBusinessId: () => null,
  });
}

test("company application submit, status, withdraw, CEO decision, and activation call exact routes", async () => {
  setupAuth("jwt-applicant");
  const seen: Array<{ method: string; url: string }> = [];

  const mockFetch: typeof fetch = async (input, init) => {
    const url = String(input);
    const method = (init?.method ?? "GET").toUpperCase();
    seen.push({ method, url });

    if (url.endsWith("/applications/companies") && method === "POST") {
      return new Response(
        JSON.stringify({
          id: "app-1",
          applicant: "u-1",
          applicant_email: "a@b.com",
          applicant_name: "Founder",
          requested_name: "Acme",
          industry: "Tech",
          contact_email: "a@b.com",
          contact_phone: null,
          description: "SaaS",
          request_key: "rk-1",
          submitted_at: "2026-12-18T10:00:00Z",
          state: "pending",
          decided_by: null,
          decided_at: null,
          reason: null,
          business_id: null,
          company_lifecycle_state: null,
          activation_expires_at: null,
        }),
        { status: 201, headers: { "Content-Type": "application/json" } }
      );
    }
    if (url.endsWith("/applications/mine")) {
      return new Response(JSON.stringify([]), { status: 200, headers: { "Content-Type": "application/json" } });
    }
    if (url.endsWith("/applications/app-1/withdraw")) {
      return new Response(JSON.stringify({ id: "app-1", state: "withdrawn" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    if (url.includes("/platform/applications?")) {
      return new Response(JSON.stringify([]), { status: 200, headers: { "Content-Type": "application/json" } });
    }
    if (url.endsWith("/platform/applications/app-1/decision")) {
      return new Response(
        JSON.stringify({ id: "app-1", state: "approved", activation_token: "act.token123" }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    }
    if (url.endsWith("/platform/companies/biz-1/activation/resend")) {
      return new Response(
        JSON.stringify({ business_id: "biz-1", status: "activation_pending", expires_at: null, message: "ok" }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    }
    if (url.endsWith("/platform/companies/biz-1/activation/revoke")) {
      return new Response(
        JSON.stringify({ business_id: "biz-1", status: "revoked", expires_at: null, message: "revoked" }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    }
    if (url.endsWith("/activations/accept")) {
      return new Response(
        JSON.stringify({ business_id: "biz-1", business_name: "Acme", role: "owner", status: "active" }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    }
    return new Response("unexpected", { status: 500 });
  };

  await submitCompanyApplication({ company_name: "Acme" }, mockFetch);
  await listMyApplications(mockFetch);
  await withdrawMyApplication("app-1", mockFetch);
  await listPlatformApplications("pending", mockFetch);
  const dec = await decidePlatformApplication("app-1", "approve", "Approved", mockFetch);
  assert.equal(dec.activation_token, "act.token123");
  await resendCompanyActivation("biz-1", mockFetch);
  await revokeCompanyActivation("biz-1", mockFetch);
  const mem = await acceptCompanyActivation("act.token123", mockFetch);
  assert.equal(mem.role, "owner");
  assert.equal(seen.length, 8);
});
