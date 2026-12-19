import test from "node:test";
import assert from "node:assert/strict";
import { configureApiAuthAdapter, resetApiAuthAdapterForTests } from "@/lib/api/client";
import {
  exportCompanyReportApi,
  fetchClientReportApi,
  fetchCompanyReportApi,
  fetchEmployeeSelfReportApi,
} from "@/lib/api/reports";

test("analytics API helpers hit exact role-scoped report and export endpoints", async () => {
  const urls: string[] = [];
  configureApiAuthAdapter({
    getAccessToken: () => "jwt-p8",
    refreshAccessToken: async () => null,
    getBusinessId: () => "biz-p8",
  });

  const mockFetch: typeof fetch = async (input) => {
    const url = String(input);
    urls.push(url);
    if (url.includes("/export")) {
      return new Response("user_id,full_name\n", {
        status: 200,
        headers: {
          "Content-Type": "text/csv",
          "Content-Disposition": 'attachment; filename="company-analytics.csv"',
        },
      });
    }
    return new Response(
      JSON.stringify({
        business_id: "biz-p8",
        user_id: "u1",
        client_id: "c1",
        generated_at: "2026-12-18T00:00:00Z",
        staff_metrics: [],
        published_projects: [],
      }),
      { status: 200, headers: { "Content-Type": "application/json" } }
    );
  };

  try {
    await fetchCompanyReportApi(mockFetch);
    await fetchEmployeeSelfReportApi(mockFetch);
    await fetchClientReportApi(mockFetch);
    const csv = await exportCompanyReportApi("csv", mockFetch);
    assert.equal(csv.filename, "company-analytics.csv");
    assert.ok(urls[0].endsWith("/reports/company"));
    assert.ok(urls[1].endsWith("/reports/me"));
    assert.ok(urls[2].endsWith("/reports/client"));
    assert.ok(urls[3].endsWith("/reports/export?format=csv"));
  } finally {
    resetApiAuthAdapterForTests();
  }
});
