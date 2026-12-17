import test from "node:test";
import assert from "node:assert/strict";

import { formatUtcDate, formatUtcDateTime, formatUtcTime } from "@/lib/format";
import {
  INITIAL_CLIENTS,
  INITIAL_COMMITMENTS,
  INITIAL_DOCUMENTS,
  INITIAL_INTERACTIONS,
  INITIAL_TEAM,
} from "@/data/mockData";

test("UTC formatters return deterministic output and handle invalid/empty strings", () => {
  assert.equal(formatUtcDate("2026-10-12T10:15:00Z"), "Oct 12, 2026");
  assert.equal(formatUtcTime("2026-10-12T10:15:00Z"), "10:15 AM UTC");
  assert.match(formatUtcDateTime("2026-10-12T10:15:00Z"), /Oct 12, 2026/);
  assert.equal(formatUtcDate(""), "");
  assert.equal(formatUtcDate("not-a-date"), "");
});

test("fixture invariants preserve strict RBAC scoping across owner, employee, and client", () => {
  const elena = INITIAL_TEAM.find((m) => m.id === "usr-emp-1")!;
  const zoya = INITIAL_TEAM.find((m) => m.id === "usr-client-zoya")!;

  // Owner sees all 5 clients
  assert.equal(INITIAL_CLIENTS.length, 5);

  // Employee Elena sees only assigned clients (Aarav + Marcus)
  const elenaClients = INITIAL_CLIENTS.filter((c) =>
    c.assignedEmployeeIds.includes(elena.id)
  );
  assert.deepEqual(
    elenaClients.map((c) => c.id),
    ["cli-aarav-1", "cli-marcus-3"]
  );

  // Client Zoya sees only Lumina Health and only shared records
  const zoyaClients = INITIAL_CLIENTS.filter(
    (c) => c.id === zoya.clientId || c.portalUserId === zoya.id
  );
  assert.deepEqual(
    zoyaClients.map((c) => c.id),
    ["cli-lumina-4"]
  );

  const zoyaInteractions = INITIAL_INTERACTIONS.filter(
    (i) => i.clientId === "cli-lumina-4" && i.isSharedWithClient
  );
  assert.equal(zoyaInteractions.length, 1);

  const zoyaCommitments = INITIAL_COMMITMENTS.filter(
    (c) => c.clientId === "cli-lumina-4" && c.isSharedWithClient
  );
  assert.equal(zoyaCommitments.length, 1);

  // Internal unshared commitments & documents remain hidden from Zoya
  const unsharedDocsForZoya = INITIAL_DOCUMENTS.filter(
    (d) => d.clientId === "cli-lumina-4" && d.isSharedWithClient
  );
  assert.equal(unsharedDocsForZoya.length, 0);
});
