import test from "node:test";
import assert from "node:assert/strict";

import {
  ApiError,
  apiDownloadBlob,
  apiFetch,
  configureApiAuthAdapter,
  parseContentDispositionFilename,
  resetApiAuthAdapterForTests,
} from "@/lib/api/client";
import {
  getStoredToken,
  saveAuthSession,
} from "@/lib/auth-client";
import { publicEnv } from "@/lib/env";
import { isSafeInternalPath } from "@/lib/navigation";

test("workspace selection is captured before auth and retained across retry", async () => {
  let selected = "original";
  const seen: (string | null)[] = [];
  configureApiAuthAdapter({
    getBusinessId: () => selected,
    getAccessToken: async () => { selected = "second"; return "old"; },
    refreshAccessToken: async () => { selected = "third"; return "renewed"; },
  });
  try {
    await apiFetch("/clients", { method: "POST", body: "{}" }, async (_, init) => {
      seen.push(new Headers(init?.headers).get("X-Business-Id"));
      return new Response("{}", { status: seen.length === 1 ? 401 : 200,
        headers: { "Content-Type": "application/json" } });
    });
    assert.deepEqual(seen, ["original", "original"]);
  } finally {
    resetApiAuthAdapterForTests();
  }
});

test("apiFetch forwards Bearer token and X-Business-Id and parses ApiError cleanly", async () => {
  resetApiAuthAdapterForTests();
  configureApiAuthAdapter({
    getAccessToken: () => "jwt-token-1",
    refreshAccessToken: async () => null,
    getBusinessId: () => "biz-uuid-123",
  });

  const seenHeaders: Array<{ auth: string | null; biz: string | null }> = [];
  const mockFetch: typeof fetch = async (_input, init) => {
    const h = new Headers(init?.headers);
    seenHeaders.push({ auth: h.get("Authorization"), biz: h.get("X-Business-Id") });
    return new Response(JSON.stringify({ ok: true }), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  };

  const ok = await apiFetch<{ ok: boolean }>("/auth/me", {}, mockFetch);
  assert.equal(ok.ok, true);
  assert.deepEqual(seenHeaders, [{ auth: "Bearer jwt-token-1", biz: "biz-uuid-123" }]);

  // 422 Pydantic validation list error parsing
  const failFetch: typeof fetch = async () =>
    new Response(
      JSON.stringify({ detail: [{ loc: ["body", "email"], msg: "value is not a valid email address" }] }),
      { status: 422, headers: { "Content-Type": "application/json" } }
    );
  await assert.rejects(
    () => apiFetch("/clients", { method: "POST", body: JSON.stringify({}) }, failFetch),
    (err: unknown) =>
      err instanceof ApiError &&
      err.status === 422 &&
      err.detail.includes("valid email")
  );
});

test("apiFetch performs single-flight token refresh and retries once on 401", async () => {
  resetApiAuthAdapterForTests();
  let currentToken = "expired-jwt";
  let refreshCalls = 0;
  let unauthorizedCalls = 0;

  configureApiAuthAdapter({
    getAccessToken: () => currentToken,
    refreshAccessToken: async () => {
      refreshCalls += 1;
      await new Promise((r) => setTimeout(r, 15));
      currentToken = "fresh-jwt";
      return currentToken;
    },
    getBusinessId: () => "biz-1",
    onUnauthorized: () => {
      unauthorizedCalls += 1;
    },
  });

  const mockFetch: typeof fetch = async (_input, init) => {
    const auth = new Headers(init?.headers).get("Authorization");
    if (auth === "Bearer expired-jwt") {
      return new Response(JSON.stringify({ detail: "Expired" }), {
        status: 401,
        headers: { "Content-Type": "application/json" },
      });
    }
    return new Response(JSON.stringify({ tokenUsed: auth }), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  };

  const [r1, r2] = await Promise.all([
    apiFetch<{ tokenUsed: string }>("/clients", {}, mockFetch),
    apiFetch<{ tokenUsed: string }>("/dashboard/overview", {}, mockFetch),
  ]);

  assert.equal(refreshCalls, 1);
  assert.equal(unauthorizedCalls, 0);
  assert.equal(r1.tokenUsed, "Bearer fresh-jwt");
  assert.equal(r2.tokenUsed, "Bearer fresh-jwt");
});

test("apiFetch triggers onUnauthorized when refresh fails or retry still returns 401, but skips refresh on public auth login", async () => {
  resetApiAuthAdapterForTests();
  let refreshCalls = 0;
  let unauthorizedCalls = 0;

  configureApiAuthAdapter({
    getAccessToken: () => "stale-jwt",
    refreshAccessToken: async () => {
      refreshCalls += 1;
      return null;
    },
    getBusinessId: () => null,
    onUnauthorized: () => {
      unauthorizedCalls += 1;
    },
  });

  const always401: typeof fetch = async () =>
    new Response(JSON.stringify({ detail: "Invalid credentials" }), {
      status: 401,
      headers: { "Content-Type": "application/json" },
    });

  // Public login should NOT refresh or call onUnauthorized
  await assert.rejects(
    () => apiFetch("/auth/login", { method: "POST", body: "{}" }, always401),
    (err: unknown) => err instanceof ApiError && err.status === 401
  );
  assert.equal(refreshCalls, 0);
  assert.equal(unauthorizedCalls, 0);

  // Protected endpoint SHOULD refresh once and then trigger onUnauthorized
  await assert.rejects(
    () => apiFetch("/auth/me", {}, always401),
    (err: unknown) => err instanceof ApiError && err.status === 401
  );
  assert.equal(refreshCalls, 1);
  assert.equal(unauthorizedCalls, 1);
});

test("apiDownloadBlob parses and sanitizes Content-Disposition filenames and forwards auth headers", async () => {
  resetApiAuthAdapterForTests();
  configureApiAuthAdapter({
    getAccessToken: () => "dl-token",
    refreshAccessToken: async () => null,
    getBusinessId: () => "biz-9",
  });

  assert.equal(
    parseContentDispositionFilename('attachment; filename="../Secret; Brief.pdf"', "doc.pdf"),
    "Secret_Brief.pdf"
  );
  assert.equal(
    parseContentDispositionFilename("attachment; filename*=UTF-8''contract%20v2.docx", "doc.docx"),
    "contract_v2.docx"
  );

  const mockFetch: typeof fetch = async (_input, init) => {
    const h = new Headers(init?.headers);
    assert.equal(h.get("Authorization"), "Bearer dl-token");
    assert.equal(h.get("X-Business-Id"), "biz-9");
    return new Response(new Blob(["pdf-bytes"], { type: "application/pdf" }), {
      status: 200,
      headers: {
        "Content-Type": "application/pdf",
        "Content-Disposition": 'attachment; filename="verified-brief.pdf"',
      },
    });
  };

  const result = await apiDownloadBlob("/clients/c1/documents/d1/download", "fallback.pdf", {}, mockFetch);
  assert.equal(result.filename, "verified-brief.pdf");
  assert.equal(await result.blob.text(), "pdf-bytes");
});

test("demo mode is off by default, static tokens are never stored in localStorage, and redirect paths reject external origins", () => {
  assert.equal(publicEnv.enableDemoMode, false);
  saveAuthSession("secret-jwt-should-not-persist", "biz-1");
  assert.equal(getStoredToken(), null);

  assert.equal(isSafeInternalPath("/clients/123?tab=docs"), "/clients/123?tab=docs");
  assert.equal(isSafeInternalPath("//evil.example.com"), "/");
  assert.equal(isSafeInternalPath("https://evil.example.com"), "/");
  assert.equal(isSafeInternalPath("/\\evil"), "/");
  assert.equal(isSafeInternalPath(null), "/");
});
