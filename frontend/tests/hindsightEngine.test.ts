import test from "node:test";
import assert from "node:assert/strict";

import {
  INITIAL_CLIENTS,
  INITIAL_COMMITMENTS,
  INITIAL_INTERACTIONS,
  INITIAL_MEMORIES,
} from "@/data/mockData";
import {
  type ContentDraftKind,
  generatePersonalizedDraft,
  runLocalHindsightQuery,
} from "@/services/hindsightEngine";

const aarav = INITIAL_CLIENTS.find((c) => c.id === "cli-aarav-1")!;

test("recalls budget from saved memory and falls back transparently after deletion", () => {
  const withMem = runLocalHindsightQuery(
    "What is the client's budget?",
    aarav,
    INITIAL_MEMORIES,
    INITIAL_INTERACTIONS,
    INITIAL_COMMITMENTS
  );
  assert.equal(withMem.mode, "recall");
  assert.match(withMem.answer, /Saved Budget Fact/);
  assert.match(withMem.answer, /₹25,000/);
  assert.equal(withMem.evidence.length, 1);

  const withoutBudgetMem = runLocalHindsightQuery(
    "What is the client's budget?",
    aarav,
    INITIAL_MEMORIES.filter((m) => m.category !== "budget"),
    INITIAL_INTERACTIONS,
    INITIAL_COMMITMENTS
  );
  assert.match(withoutBudgetMem.answer, /Profile Default/);
  assert.equal(withoutBudgetMem.evidence.length, 0);
});

test("reflects preference evolution preserving historical minimal and current professional preferences", () => {
  const res = runLocalHindsightQuery(
    "What does this client currently prefer and what was their original preference?",
    aarav,
    INITIAL_MEMORIES,
    INITIAL_INTERACTIONS,
    INITIAL_COMMITMENTS
  );
  assert.equal(res.mode, "reflect");
  assert.match(res.answer, /professional/i);
  assert.match(res.answer, /minimal/i);
  assert.equal(res.evidence.length, 2);
});

test("excludes corrected memories from recall and uses new active correction", () => {
  const modifiedMemories = INITIAL_MEMORIES.map((m) =>
    m.id === "mem-103" ? { ...m, status: "corrected" as const } : m
  );
  modifiedMemories.unshift({
    ...INITIAL_MEMORIES[2],
    id: "mem-103-corr",
    text: "Updated preference: amber-gold editorial theme with executive trust badges.",
    previousText: INITIAL_MEMORIES[2].text,
    status: "active",
    retainedAt: "2026-12-16T10:00:00Z",
  });

  const res = runLocalHindsightQuery(
    "What does this client prefer?",
    aarav,
    modifiedMemories,
    INITIAL_INTERACTIONS,
    INITIAL_COMMITMENTS
  );
  assert.match(res.answer, /amber-gold editorial theme/);
  assert.equal(
    res.evidence.some((e) => e.memoryId === "mem-103"),
    false
  );
});

test("returns empty evidence on unmatched general queries", () => {
  const res = runLocalHindsightQuery(
    "quantum cryptography satellite telemetry",
    aarav,
    INITIAL_MEMORIES,
    INITIAL_INTERACTIONS,
    INITIAL_COMMITMENTS
  );
  assert.equal(res.evidence.length, 0);
  assert.match(res.answer, /No retained Hindsight memories match/);
});

test("next-meeting recommendations cite explicit sources and all 6 draft types generate personalized copy", () => {
  const agenda = runLocalHindsightQuery(
    "What should I discuss in the next meeting?",
    aarav,
    INITIAL_MEMORIES,
    INITIAL_INTERACTIONS,
    INITIAL_COMMITMENTS
  );
  assert.match(agenda.answer, /Source: Saved memory/);

  const kinds: ContentDraftKind[] = [
    "Follow-up Message",
    "Professional Email",
    "Client Meeting Summary",
    "Proposal",
    "Requirement Summary",
    "Recommendations",
  ];
  for (const kind of kinds) {
    const draft = generatePersonalizedDraft(
      kind,
      aarav,
      INITIAL_MEMORIES,
      INITIAL_COMMITMENTS,
      "Friday demo"
    );
    assert.ok(draft.title.includes(aarav.companyName));
    assert.ok(draft.body.includes("₹25,000"));
    assert.ok(draft.evidence.length > 0);
  }
});
