import test from "node:test";
import assert from "node:assert/strict";
import { configureApiAuthAdapter, resetApiAuthAdapterForTests } from "@/lib/api/client";
import { askPlatformCeoAiApi, askScopedAiApi, getAiStatusApi } from "@/lib/api/ai";

test("AI assistant API helpers hit scoped status, ask, and platform advisor endpoints", async () => {
  const urls: string[] = [];
  configureApiAuthAdapter({
    getAccessToken: () => "jwt-p9",
    refreshAccessToken: async () => null,
    getBusinessId: () => "biz-p9",
  });

  const mockFetch: typeof fetch = async (input) => {
    urls.push(String(input));
    return new Response(
      JSON.stringify({
        groq_status: "configured",
        hindsight_status: "degraded",
        supabase_memory_status: "connected",
        detail: "ok",
        answer: "Grounded answer",
        mode: "Answer",
        provider_status: "degraded",
        degraded: true,
        evidence: [],
        scope_summary: "role=client",
      }),
      { status: 200, headers: { "Content-Type": "application/json" } }
    );
  };

  try {
    const st = await getAiStatusApi(mockFetch);
    assert.equal(st.groq_status, "configured");
    const ans = await askScopedAiApi({ query: "Status?", project_id: "p1" }, mockFetch);
    assert.equal(ans.degraded, true);
    await askPlatformCeoAiApi("Risks?", mockFetch);
    assert.ok(urls[0].endsWith("/ai/status"));
    assert.ok(urls[1].endsWith("/ai/ask"));
    assert.ok(urls[2].endsWith("/platform/ai/ask"));
  } finally {
    resetApiAuthAdapterForTests();
  }
});
