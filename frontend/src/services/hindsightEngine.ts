import type {
  AssistantEvidence,
  ClientProfile,
  CommitmentRecord,
  InteractionRecord,
  MemoryUnit,
} from "@/types/domain";
import { formatUtcDate } from "@/lib/format";

export type ContentDraftKind =
  | "Follow-up Message"
  | "Professional Email"
  | "Client Meeting Summary"
  | "Proposal"
  | "Requirement Summary"
  | "Recommendations";

export function runLocalHindsightQuery(
  query: string,
  client: ClientProfile,
  memories: MemoryUnit[],
  interactions: InteractionRecord[],
  commitments: CommitmentRecord[]
): {
  mode: "recall" | "reflect";
  answer: string;
  evidence: AssistantEvidence[];
  genericComparison: string;
} {
  const q = query.toLowerCase();
  const clientMemories = memories
    .filter((m) => m.clientId === client.id && m.status !== "corrected")
    .sort((a, b) => b.retainedAt.localeCompare(a.retainedAt));

  const current = clientMemories.filter(m => m.status === "active");
  const preference = current.find(m => m.category === "preference");
  const budget = current.find(m => m.category === "budget");
  const toEvidence = (items: MemoryUnit[]): AssistantEvidence[] =>
    items.map((m) => ({
      memoryId: m.id,
      text: m.text,
      category: m.category,
      occurredAt: m.occurredAt,
      sourceLabel: `${m.sourceType.toUpperCase()} · ${m.interactionId ?? m.documentId ?? m.id}`,
      status: m.status,
    }));

  const isReflectQuery =
    q.includes("change") ||
    q.includes("evolve") ||
    q.includes("original") ||
    q.includes("currently prefer") ||
    q.includes("repeated") ||
    q.includes("pattern") ||
    q.includes("recommend") ||
    q.includes("next meeting") ||
    q.includes("discuss");

  if (q.includes("prefer") || q.includes("original") || q.includes("change")) {
    const prefMems = clientMemories.filter((m) => m.category === "preference");
    const activePrefs = prefMems.filter((m) => m.status === "active");
    const pastPrefs = prefMems.filter((m) => m.status === "superseded");
    const evidenceItems = prefMems;

    const currentText =
      activePrefs[0]?.text ??
      (client.currentPreferences[0]
        ? `${client.currentPreferences[0]} (Profile default — no active preference memory saved)`
        : "No current preference recorded yet.");
    const originalText =
      pastPrefs[0]?.text ??
      (client.historicalPreferences[0]
        ? `${client.historicalPreferences[0]} (Profile history)`
        : "No earlier superseded preference recorded.");

    return {
      mode: "reflect",
      answer: `Across ${client.name}'s retained history at ${client.companyName}:\n\n• **Current Preference:** ${currentText}\n• **Original / Historical Preference:** ${originalText}\n\n${
        evidenceItems.length > 0
          ? `Grounded in ${evidenceItems.length} retained preference record(s); earlier beliefs remain preserved with their original timestamps.`
          : "Note: No preference memories are currently saved for this client, so profile defaults are shown."
      }`,
      evidence: toEvidence(evidenceItems),
      genericComparison: `Generic LLM (without Hindsight): "I don't know ${client.name}'s current or previous design preferences unless you include the conversation transcript."`,
    };
  }

  if (q.includes("budget") || q.includes("cost") || q.includes("price")) {
    const budgetMems = clientMemories
      .filter((m) => m.status === "active")
      .filter((m) => m.category === "budget" || /₹|\$|budget|retainer/i.test(m.text));
    const evidenceItems = budgetMems;
    return {
      mode: "recall",
      answer: budgetMems[0]
        ? `**Saved Budget Fact (${formatUtcDate(budgetMems[0].occurredAt)}):** ${budgetMems[0].text}`
        : `**Profile Default (no retained budget memory found):** ${client.budgetDisplay}`,
      evidence: toEvidence(evidenceItems),
      genericComparison: `Generic LLM (without Hindsight): "I cannot verify ${client.name}'s budget without access to your past emails or CRM notes."`,
    };
  }

  if (q.includes("complaint") || q.includes("issue") || q.includes("pain")) {
    const complaintMems = clientMemories.filter(
      (m) => m.category === "complaint" || m.category === "feedback"
    );
    if (!complaintMems.length) {
      return {
        mode: "reflect",
        answer: `No complaints have been recorded for ${client.name}. Retained feedback remains positive.`,
        evidence: toEvidence(clientMemories.slice(0, 2)),
        genericComparison: `Generic LLM (without Hindsight): "No complaint history is available in this session."`,
      };
    }
    return {
      mode: "reflect",
      answer: `Key complaints & friction points recalled for ${client.name}:\n\n${complaintMems
        .map((m) => `• ${m.text}`)
        .join("\n")}\n\n**Actionable Insight:** Address these directly before proposing new deliverables.`,
      evidence: toEvidence(complaintMems),
      genericComparison: `Generic LLM (without Hindsight): "I have no record of past customer complaints for this account."`,
    };
  }

  if (q.includes("promise") || q.includes("commit") || q.includes("deadline") || q.includes("owe")) {
    const openCommitments = commitments.filter(
      (c) => c.clientId === client.id && c.status !== "completed" && c.status !== "cancelled"
    );
    const commitMems = clientMemories.filter((m) => m.category === "commitment");
    return {
      mode: "recall",
      answer: openCommitments.length
        ? `Active commitments to ${client.name}:\n\n${openCommitments
            .map(
              (c) =>
                `• **${c.title}** — Status: \`${c.status.replace("_", " ")}\` (Due ${formatUtcDate(
                  c.dueDate
                )})`
            )
            .join("\n")}`
        : `There are currently no open commitments for ${client.name}.`,
      evidence: toEvidence(commitMems.length ? commitMems : clientMemories.slice(0, 3)),
      genericComparison: `Generic LLM (without Hindsight): "I cannot see open promises or deadlines across your team's meetings."`,
    };
  }

  if (q.includes("discuss") || q.includes("next meeting") || q.includes("recommend")) {
    const openCommitments = commitments.filter(
      (c) => c.clientId === client.id && c.status !== "completed" && c.status !== "cancelled"
    );
    const prefSource = preference
      ? `Saved memory (${formatUtcDate(preference.occurredAt)} · ${preference.interactionId ?? preference.id})`
      : "Profile default";
    const budgetSource = budget
      ? `Saved memory (${formatUtcDate(budget.occurredAt)} · ${budget.interactionId ?? budget.id})`
      : "Profile default";
    const commitSource = openCommitments[0]
      ? `Commitment (${openCommitments[0].id} · Due ${formatUtcDate(openCommitments[0].dueDate)})`
      : "No open commitment";

    return {
      mode: "reflect",
      answer: `Recommended agenda for your next meeting with **${client.name}** (${client.companyName}):\n\n1. **Align on Current Preferences:** ${preference?.text ?? client.currentPreferences[0] ?? "Confirm latest visual direction"} — *Source: ${prefSource}*\n2. **Budget Guardrail:** Keep scope anchored to **${budget?.text ?? client.budgetDisplay}** — *Source: ${budgetSource}*\n3. **Open Deliverables:** ${
        openCommitments[0]?.title ?? "Review upcoming phase milestones"
      } — *Source: ${commitSource}*\n4. **Key Requirements:** Verify ${client.keyRequirements[0] ?? "technical sign-off"}.`,
      evidence: toEvidence(current.slice(0, 4)),
      genericComparison: `Generic LLM (without Hindsight): "Here is a generic client meeting agenda: 1. Introductions, 2. Project status, 3. Next steps."`,
    };
  }

  // Keyword fallback across retained facts & interactions
  const terms = q.split(/\s+/).filter((t) => t.length > 2);
  const scored = clientMemories.filter(m => m.status === "active")
    .map((m) => ({
      m,
      score: terms.reduce((acc, term) => (m.text.toLowerCase().includes(term) ? acc + 1 : acc), 0),
    }))
    .sort((a, b) => b.score - a.score);

  const topMems = scored.filter(s => s.score > 0).slice(0, 4).map(s => s.m);

  const lastInteraction = interactions
    .filter((i) => i.clientId === client.id)
    .sort((a, b) => new Date(b.occurredAt).getTime() - new Date(a.occurredAt).getTime())[0];

  return {
    mode: isReflectQuery ? "reflect" : "recall",
    answer: topMems.length
      ? `Based on ${topMems.length} retained Hindsight memories for **${client.name}** (${client.companyName}):\n\n${topMems
          .map((m) => `• [${m.category}] ${m.text}`)
          .join("\n")}${
          lastInteraction
            ? `\n\nMost recent recorded touchpoint: **${lastInteraction.title}** (${formatUtcDate(
                lastInteraction.occurredAt
              )}).`
            : ""
        }`
      : `No retained Hindsight memories match "${query}" for ${client.name} yet. Log an interaction to retain new facts.`,
    evidence: toEvidence(topMems),
    genericComparison: `Generic LLM (without Hindsight): "I do not have persistent memory of ${client.name}'s prior conversations or requirements."`,
  };
}

export function generatePersonalizedDraft(
  kind: ContentDraftKind,
  client: ClientProfile,
  memories: MemoryUnit[],
  commitments: CommitmentRecord[],
  extraPrompt: string
): {
  title: string;
  body: string;
  evidence: AssistantEvidence[];
} {
  const clientMems = memories
    .filter((m) => m.clientId === client.id && m.status === "active")
    .sort((a,b) => b.retainedAt.localeCompare(a.retainedAt));
  const facts = (category: MemoryUnit["category"], fallback: string[]) => {
    const current = clientMems.filter(m => m.category === category).map(m => m.text);
    return current.length ? current : fallback;
  };
  client = {
    ...client,
    currentPreferences: facts("preference", client.currentPreferences),
    keyRequirements: facts("requirement", client.keyRequirements),
    budgetDisplay: facts("budget", [client.budgetDisplay])[0],
  };
  const openCommit = commitments.find(
    (c) => c.clientId === client.id && c.status !== "completed" && c.status !== "cancelled"
  );

  const prefLine = client.currentPreferences[0] ?? "your preferred design direction";
  const reqLine = client.keyRequirements[0] ?? "your core deliverables";
  const noteSuffix = extraPrompt.trim() ? `\n\nContext noted: ${extraPrompt.trim()}` : "";

  const templates: Record<ContentDraftKind, string> = {
    "Follow-up Message": `Hi ${client.name.split(" ")[0]}, quick follow-up for ${client.companyName} — we've aligned our latest work around ${prefLine.toLowerCase()} while staying within your ${client.budgetDisplay} budget. Next milestone: ${openCommit?.title ?? reqLine}. Would tomorrow work for a quick sign-off?${noteSuffix}`,
    "Professional Email": `Subject: ${client.companyName} — Next Milestone & Alignment Update\n\nHi ${client.name},\n\nThank you for your continued feedback. Based on our retained project history:\n• Visual & Product Direction: ${prefLine}\n• Priority Requirement: ${reqLine}\n• Approved Budget Guardrail: ${client.budgetDisplay}\n\nNext Step: ${openCommit?.title ?? "Confirming our upcoming sprint deliverable"}. Please reply when you're ready for us to proceed.${noteSuffix}\n\nWarm regards,\nPixelCraft Digital Studio`,
    "Client Meeting Summary": `Meeting Summary — ${client.companyName} (${client.name})\n\n1. Active Preferences: ${client.currentPreferences.join("; ") || "Standard enterprise polish"}\n2. Core Requirements: ${client.keyRequirements.join("; ") || "Scope in review"}\n3. Budget Confirmed: ${client.budgetDisplay}\n4. Action Item: ${openCommit?.title ?? "Deliver updated milestone review"}${noteSuffix}`,
    Proposal: `Tailored Scope Proposal for ${client.companyName}\n\nPrepared for: ${client.name}\nTarget Investment: ${client.budgetDisplay}\n\nWhy This Fits Your History:\n• Incorporates your evolved preference for ${prefLine.toLowerCase()}\n• Directly addresses: ${reqLine}\n• Includes milestone checkpoints and human-reviewed sign-off prior to launch.${noteSuffix}`,
    "Requirement Summary": `Verified Requirement Brief — ${client.companyName}\n\n${client.keyRequirements.map((r, i) => `${i + 1}. ${r}`).join("\n")}\n\nConstraints: Budget ${client.budgetDisplay}; Current Preference: ${prefLine}.${noteSuffix}`,
    Recommendations: `AI Strategic Recommendations for ${client.name} (${client.companyName})\n\n1. Lead with trust & proof: emphasize "${prefLine}" (Source: ${
      clientMems.find((m) => m.category === "preference")
        ? `Saved memory ${formatUtcDate(clientMems.find((m) => m.category === "preference")!.occurredAt)}`
        : "Client profile"
    }).\n2. Protect retention: close out "${openCommit?.title ?? reqLine}" ahead of schedule (Source: ${
      openCommit ? `Commitment due ${formatUtcDate(openCommit.dueDate)}` : "Requirements"
    }).\n3. Reference budget & history: keep deliverables aligned with ${client.budgetDisplay} and past decisions (${client.recentDecisions[0] ?? "initial scope"}).${noteSuffix}`,
  };

  return {
    title: `${kind} — ${client.companyName}`,
    body: templates[kind],
    evidence: clientMems.map((m) => ({
      memoryId: m.id,
      text: m.text,
      category: m.category,
      occurredAt: m.occurredAt,
      sourceLabel: `${m.sourceType.toUpperCase()} · ${m.interactionId ?? m.id}`,
      status: m.status,
    })),
  };
}
