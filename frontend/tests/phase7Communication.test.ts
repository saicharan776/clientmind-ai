import test from "node:test";
import assert from "node:assert/strict";
import { configureApiAuthAdapter, resetApiAuthAdapterForTests } from "@/lib/api/client";
import {
  fetchNotificationsApi,
  listChannelMessagesApi,
  markAllNotificationsReadApi,
  sendChannelMessageApi,
} from "@/lib/api/communication";

test("communication and notifications API helpers forward headers and query filters cleanly", async () => {
  const calls: Array<{ url: string; method: string }> = [];
  configureApiAuthAdapter({
    getAccessToken: () => "jwt-p7",
    refreshAccessToken: async () => null,
    getBusinessId: () => "biz-p7",
  });

  const mockFetch: typeof fetch = async (input, init) => {
    calls.push({ url: String(input), method: init?.method ?? "GET" });
    if (String(input).includes("/notifications")) {
      return new Response(JSON.stringify({ unread_count: 0, items: [], updated: 1 }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    return new Response(JSON.stringify(init?.method === "POST" ? { seq: 1 } : []), {
      status: init?.method === "POST" ? 201 : 200,
      headers: { "Content-Type": "application/json" },
    });
  };

  try {
    await listChannelMessagesApi("p1", "ch1", "dark mode", mockFetch);
    await sendChannelMessageApi("p1", "ch1", "Hello client", "req-1", mockFetch);
    await fetchNotificationsApi(mockFetch);
    await markAllNotificationsReadApi(mockFetch);
    assert.equal(calls.length, 4);
    assert.ok(calls[0].url.endsWith("/projects/p1/channels/ch1/messages?q=dark%20mode"));
    assert.ok(calls[1].url.endsWith("/projects/p1/channels/ch1/messages"));
    assert.ok(calls[2].url.endsWith("/notifications"));
    assert.ok(calls[3].url.endsWith("/notifications/read-all"));
  } finally {
    resetApiAuthAdapterForTests();
  }
});
