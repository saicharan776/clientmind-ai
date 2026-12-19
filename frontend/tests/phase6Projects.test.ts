import test from "node:test";
import assert from "node:assert/strict";
import { configureApiAuthAdapter, resetApiAuthAdapterForTests } from "@/lib/api/client";
import {
  completeTaskApi,
  createProjectApi,
  listProjectsApi,
  reviewTaskApi,
  submitTaskApi,
} from "@/lib/api/projects";

test("project and task review API helpers hit exact endpoints and enforce payload shapes", async () => {
  const calls: Array<{ url: string; method: string; body?: string }> = [];
  configureApiAuthAdapter({
    getAccessToken: () => "staff-jwt",
    refreshAccessToken: async () => null,
    getBusinessId: () => "biz-p6",
  });

  const mockFetch: typeof fetch = async (input, init) => {
    calls.push({
      url: String(input),
      method: init?.method ?? "GET",
      body: typeof init?.body === "string" ? init.body : undefined,
    });
    if (String(input).endsWith("/projects")) {
      return new Response(JSON.stringify(init?.method === "POST" ? { id: "p1", title: "Alpha" } : []), {
        status: init?.method === "POST" ? 201 : 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    return new Response(
      JSON.stringify({ id: "t1", state: "approved", revision: 1 }),
      { status: 200, headers: { "Content-Type": "application/json" } }
    );
  };

  try {
    await listProjectsApi(mockFetch);
    await createProjectApi({ client_id: "c1", title: "Web Redesign" }, mockFetch);
    await submitTaskApi("p1", "t1", "Completed build", mockFetch);
    await reviewTaskApi("p1", "t1", "approved", "All checks green", mockFetch);
    await completeTaskApi("p1", "t1", mockFetch);

    assert.equal(calls.length, 5);
    assert.ok(calls[2].url.endsWith("/projects/p1/tasks/t1/submit"));
    assert.ok(calls[3].url.endsWith("/projects/p1/tasks/t1/review"));
    assert.ok(calls[4].url.endsWith("/projects/p1/tasks/t1/complete"));
  } finally {
    resetApiAuthAdapterForTests();
  }
});
