"use client";

import { usePathname } from "next/navigation";
import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";
import { useAuthSession } from "@/hooks/useAuthSession";
import {
  INITIAL_ASSISTANT_THREADS,
  INITIAL_AUDIT_LOGS,
  INITIAL_CLIENTS,
  INITIAL_COMMITMENTS,
  INITIAL_DOCUMENTS,
  INITIAL_INTERACTIONS,
  INITIAL_MEMORIES,
  INITIAL_TEAM,
  INITIAL_WORKSPACE,
} from "@/data/mockData";
import {
  ContentDraftKind,
  generatePersonalizedDraft,
  runLocalHindsightQuery,
} from "@/services/hindsightEngine";
import { findDuplicateDocument } from "@/lib/documents";
import {
  AssistantMessage,
  BusinessWorkspace,
  ClientProfile,
  ClientStatus,
  CommitmentRecord,
  CommitmentStatus,
  CommitmentType,
  DocumentRecord,
  InteractionChannel,
  InteractionRecord,
  MemoryAuditEntry,
  MemoryCategory,
  MemoryUnit,
  TeamMember,
  UserRole,
} from "@/types/domain";

const STORAGE_KEY = "clientmind_ui_state_v1";

export interface ToastItem {
  id: string;
  title: string;
  tone: "indigo" | "emerald" | "amber" | "rose";
}

interface PersistedState {
  workspace: BusinessWorkspace;
  team: TeamMember[];
  activeUserId: string;
  clients: ClientProfile[];
  interactions: InteractionRecord[];
  documents: DocumentRecord[];
  memories: MemoryUnit[];
  auditLogs: MemoryAuditEntry[];
  commitments: CommitmentRecord[];
  assistantThreads: Record<string, AssistantMessage[]>;
  onboardingDismissed?: boolean;
}

const DEFAULT_STATE: PersistedState = {
  workspace: INITIAL_WORKSPACE,
  team: INITIAL_TEAM,
  activeUserId: INITIAL_TEAM[0].id,
  clients: INITIAL_CLIENTS,
  interactions: INITIAL_INTERACTIONS,
  documents: INITIAL_DOCUMENTS,
  memories: INITIAL_MEMORIES,
  auditLogs: INITIAL_AUDIT_LOGS,
  commitments: INITIAL_COMMITMENTS,
  assistantThreads: INITIAL_ASSISTANT_THREADS,
  onboardingDismissed: false,
};

interface ClientMindContextValue extends PersistedState {
  activeUser: TeamMember;
  activeRole: UserRole;
  visibleClients: ClientProfile[];
  visibleInteractions: InteractionRecord[];
  visibleDocuments: DocumentRecord[];
  visibleMemories: MemoryUnit[];
  visibleCommitments: CommitmentRecord[];
  visibleAuditLogs: MemoryAuditEntry[];
  toasts: ToastItem[];
  dismissToast: (id: string) => void;
  pushToast: (title: string, tone?: ToastItem["tone"]) => void;
  switchActiveUser: (userId: string) => void;
  dismissOnboarding: () => void;
  resetDemoData: () => void;
  updateWorkspace: (patch: Partial<BusinessWorkspace>) => void;
  createClient: (input: {
    name: string;
    companyName: string;
    email: string;
    phone: string;
    industry: string;
    budgetDisplay: string;
    internalNotes: string;
  }) => ClientProfile;
  updateClient: (clientId: string, patch: Partial<ClientProfile>) => void;
  archiveClient: (clientId: string) => void;
  restoreClient: (clientId: string) => void;
  logInteraction: (input: {
    clientId: string;
    channel: InteractionChannel;
    category: MemoryCategory;
    title: string;
    content: string;
    occurredAt?: string;
    isSharedWithClient: boolean;
  }) => InteractionRecord;
  uploadDocument: (input: {
    clientId: string;
    fileName: string;
    fileType: "pdf" | "docx" | "txt";
    fileSizeLabel: string;
    extractedText: string;
  }) => DocumentRecord | null;
  approveDocument: (docId: string, verifiedText: string, shareWithClient: boolean) => void;
  askAssistant: (clientId: string, query: string) => void;
  generateContent: (clientId: string, kind: ContentDraftKind, extraPrompt: string) => void;
  approveAssistantDraft: (clientId: string, messageId: string) => void;
  correctMemory: (memoryId: string, newText: string, reason: string) => void;
  deleteMemory: (memoryId: string) => void;
  createCommitment: (input: {
    clientId: string;
    title: string;
    description: string;
    type: CommitmentType;
    dueDate: string;
    requiresApproval: boolean;
    draftPreview?: string;
    isSharedWithClient: boolean;
  }) => void;
  updateCommitmentStatus: (commitmentId: string, status: CommitmentStatus) => void;
  approveCommitmentOutbound: (commitmentId: string) => void;
  inviteMember: (input: {
    name: string;
    email: string;
    role: "employee" | "client";
    title: string;
    clientId?: string;
  }) => string;
  toggleMemberStatus: (memberId: string) => void;
  toggleClientAssignment: (clientId: string, employeeId: string) => void;
}

const ClientMindContext = createContext<ClientMindContextValue | null>(null);

const LIVE_EMPTY_STATE: PersistedState = {
  workspace: {
    id: "",
    name: "",
    slug: "",
    industry: "",
    hindsightBankId: "",
    retentionDays: 365,
    plan: "Standard",
  },
  team: [],
  activeUserId: "",
  clients: [],
  interactions: [],
  documents: [],
  memories: [],
  auditLogs: [],
  commitments: [],
  assistantThreads: {},
  onboardingDismissed: true,
};

export function ClientMindProvider({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const auth = useAuthSession();
  const [state, setState] = useState<PersistedState>(
    auth.isDemoMode ? DEFAULT_STATE : LIVE_EMPTY_STATE
  );
  const [hydrated, setHydrated] = useState(false);
  const [toasts, setToasts] = useState<ToastItem[]>([]);

  useEffect(() => {
    if (!auth.isDemoMode) {
      setState(LIVE_EMPTY_STATE);
      setHydrated(true);
      return;
    }
    try {
      const raw = window.localStorage.getItem(STORAGE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw) as Partial<PersistedState>;
        if (parsed.clients && parsed.workspace && parsed.team) {
          setState({ ...DEFAULT_STATE, ...parsed });
        } else {
          setState(DEFAULT_STATE);
        }
      } else {
        setState(DEFAULT_STATE);
      }
    } catch {
      setState(DEFAULT_STATE);
    } finally {
      setHydrated(true);
    }
  }, [auth.isDemoMode]);

  useEffect(() => {
    if (!hydrated || !auth.isDemoMode) return;
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
    } catch {
      setToasts([{ id: "storage", tone: "amber", title: "Changes are in memory only. Browser storage unavailable." }]);
    }
  }, [state, hydrated, auth.isDemoMode]);

  const pushToast = useCallback((title: string, tone: ToastItem["tone"] = "indigo") => {
    const id = `toast-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
    setToasts((prev) => [...prev, { id, title, tone }]);
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 3600);
  }, []);

  const dismissToast = useCallback((id: string) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const activeUser = useMemo<TeamMember>(() => {
    if (!auth.isDemoMode) {
      return {
        id: auth.user?.id ?? "",
        name: auth.user?.full_name ?? "Signed-out User",
        email: auth.user?.email ?? "",
        role: auth.activeWorkspace?.role ?? "employee",
        title: auth.activeWorkspace?.role ?? "Member",
        status: auth.activeWorkspace?.status ?? "active",
        avatarColor: "from-indigo-600 to-violet-600",
      };
    }
    return state.team.find((m) => m.id === state.activeUserId) ?? state.team[0] ?? {
      id: "demo-fallback",
      name: "Demo Owner",
      email: "demo@clientmind.ai",
      role: "owner",
      title: "Owner",
      status: "active",
      avatarColor: "from-indigo-600 to-violet-600",
    };
  }, [auth.isDemoMode, auth.user, auth.activeWorkspace, state.team, state.activeUserId]);

  const activeRole: UserRole = !auth.isDemoMode
    ? auth.activeWorkspace?.role ?? "employee"
    : activeUser.role;

  const effectiveWorkspace = useMemo<BusinessWorkspace>(() => {
    if (!auth.isDemoMode) {
      return {
        id: auth.activeWorkspace?.business_id ?? "",
        name: auth.activeWorkspace?.business_name ?? "ClientMind AI",
        slug: auth.activeWorkspace?.business_slug ?? "",
        industry: "",
        hindsightBankId: auth.activeWorkspace?.hindsight_bank_id ?? "",
        retentionDays: 365,
        plan: "Standard",
      };
    }
    return state.workspace;
  }, [auth.isDemoMode, auth.activeWorkspace, state.workspace]);

  // Strict RBAC filtering mirrored in UI store
  const visibleClients = useMemo(() => {
    if (activeRole === "owner") return state.clients;
    if (activeRole === "employee") {
      return state.clients.filter((c) => c.assignedEmployeeIds.includes(activeUser.id));
    }
    return state.clients
      .filter((c) => c.id === activeUser.clientId || c.portalUserId === activeUser.id)
      .map((c) => ({ ...c, internalNotes: "" }));
  }, [state.clients, activeRole, activeUser]);

  const visibleClientIds = useMemo(
    () => new Set(visibleClients.map((c) => c.id)),
    [visibleClients]
  );

  const visibleInteractions = useMemo(
    () =>
      state.interactions.filter(
        (i) =>
          visibleClientIds.has(i.clientId) &&
          (activeRole !== "client" || i.isSharedWithClient)
      ),
    [state.interactions, visibleClientIds, activeRole]
  );

  const visibleDocuments = useMemo(
    () =>
      state.documents.filter(
        (d) =>
          visibleClientIds.has(d.clientId) &&
          (activeRole !== "client" || d.isSharedWithClient)
      ),
    [state.documents, visibleClientIds, activeRole]
  );

  const visibleMemories = useMemo(
    () =>
      state.memories.filter(
        (m) =>
          visibleClientIds.has(m.clientId) &&
          (activeRole !== "client" || m.isSharedWithClient)
      ),
    [state.memories, visibleClientIds, activeRole]
  );

  const visibleCommitments = useMemo(
    () =>
      state.commitments.filter(
        (c) =>
          visibleClientIds.has(c.clientId) &&
          (activeRole !== "client" || c.isSharedWithClient)
      ),
    [state.commitments, visibleClientIds, activeRole]
  );

  const visibleAuditLogs = useMemo(() => {
    if (activeRole === "client") return [];
    if (activeRole === "owner") return state.auditLogs;
    return state.auditLogs.filter((a) => !a.clientId || visibleClientIds.has(a.clientId));
  }, [state.auditLogs, activeRole, visibleClientIds]);

  const switchActiveUser = useCallback(
    (userId: string) => {
      const target = state.team.find((m) => m.id === userId);
      if (!target || target.status !== "active") return;
      setState((prev) => ({ ...prev, activeUserId: userId }));
      pushToast(`Switched view to ${target.name} (${target.role})`, "indigo");
    },
    [state.team, pushToast]
  );

  const dismissOnboarding = useCallback(() => {
    setState((prev) => ({ ...prev, onboardingDismissed: true }));
  }, []);

  const resetDemoData = useCallback(() => {
    setState(DEFAULT_STATE);
    try {
      window.localStorage.removeItem(STORAGE_KEY);
    } catch {
      // ignore storage errors
    }
    pushToast("Demo workspace data reset to defaults", "emerald");
  }, [pushToast]);

  const updateWorkspace = useCallback(
    (patch: Partial<BusinessWorkspace>) => {
      setState((prev) => ({ ...prev, workspace: { ...prev.workspace, ...patch } }));
      pushToast("Workspace settings saved", "emerald");
    },
    [pushToast]
  );

  const createClient: ClientMindContextValue["createClient"] = useCallback(
    (input) => {
      const now = new Date().toISOString();
      const newClient: ClientProfile = {
        id: `cli-${Date.now()}`,
        businessId: state.workspace.id,
        name: input.name.trim(),
        companyName: input.companyName.trim() || "Independent",
        email: input.email.trim(),
        phone: input.phone.trim(),
        industry: input.industry.trim() || "General",
        status: "active",
        budgetDisplay: input.budgetDisplay.trim() || "TBD",
        healthScore: 85,
        tags: ["new-client"],
        assignedEmployeeIds: activeRole === "employee" ? [activeUser.id] : ["usr-emp-1"],
        internalNotes: input.internalNotes.trim(),
        currentPreferences: [],
        historicalPreferences: [],
        keyRequirements: [],
        recentDecisions: [],
        lastInteractionAt: now,
        createdAt: now,
      };
      setState((prev) => ({ ...prev, clients: [newClient, ...prev.clients] }));
      pushToast(`Created client ${newClient.name}`, "emerald");
      return newClient;
    },
    [state.workspace.id, activeRole, activeUser.id, pushToast]
  );

  const updateClient = useCallback(
    (clientId: string, patch: Partial<ClientProfile>) => {
      setState((prev) => ({
        ...prev,
        clients: prev.clients.map((c) => (c.id === clientId ? { ...c, ...patch } : c)),
      }));
      pushToast("Client profile updated", "emerald");
    },
    [pushToast]
  );

  const archiveClient = useCallback(
    (clientId: string) => {
      setState((prev) => ({
        ...prev,
        clients: prev.clients.map((c) =>
          c.id === clientId ? { ...c, status: "archived" as ClientStatus } : c
        ),
      }));
      pushToast("Client archived under retention policy", "amber");
    },
    [pushToast]
  );

  const restoreClient = useCallback(
    (clientId: string) => {
      setState((prev) => ({
        ...prev,
        clients: prev.clients.map((c) =>
          c.id === clientId ? { ...c, status: "active" as ClientStatus } : c
        ),
      }));
      pushToast("Client restored to active status", "emerald");
    },
    [pushToast]
  );

  const logInteraction: ClientMindContextValue["logInteraction"] = useCallback(
    (input) => {
      const now = input.occurredAt || new Date().toISOString();
      const interactionId = `int-${Date.now()}`;
      const opId = `op_hs_${Math.random().toString(36).slice(2, 8)}`;

      const newInteraction: InteractionRecord = {
        id: interactionId,
        businessId: state.workspace.id,
        clientId: input.clientId,
        channel: input.channel,
        category: input.category,
        title: input.title.trim() || `${input.channel} update`,
        content: input.content.trim(),
        occurredAt: now,
        createdByName: activeUser.name,
        isSharedWithClient: input.isSharedWithClient,
        hindsightStatus: "retained",
        hindsightOperationId: opId,
        extractedSummary: [input.content.trim().slice(0, 120)],
      };

      const memId = `mem-${Date.now()}`;

      setState((prev) => {
        const targetClient = prev.clients.find((c) => c.id === input.clientId);
        let updatedMemories = [...prev.memories];
        let previousText: string | undefined;

        // Preserve historical preference when a new preference is retained
        if (input.category === "preference") {
          const prevActivePref = updatedMemories.find(
            (m) =>
              m.clientId === input.clientId &&
              m.category === "preference" &&
              m.status === "active"
          );
          if (prevActivePref) {
            previousText = prevActivePref.text;
            updatedMemories = updatedMemories.map((m) =>
              m.id === prevActivePref.id ? { ...m, status: "superseded" } : m
            );
          }
        }

        const newMemory: MemoryUnit = {
          id: memId,
          businessId: prev.workspace.id,
          clientId: input.clientId,
          bankId: prev.workspace.hindsightBankId,
          category: input.category,
          factType: input.category === "preference" ? "observation" : "world",
          text: input.content.trim(),
          previousText,
          status: "active",
          confidence: 0.96,
          sourceType: input.channel === "portal" ? "portal" : "manual",
          interactionId,
          tags: [
            `client:${input.clientId}`,
            `category:${input.category}`,
            `source:${input.channel === "portal" ? "portal" : "manual"}`,
            ...(input.isSharedWithClient ? ["portal_visible:true"] : []),
          ],
          occurredAt: now,
          retainedAt: new Date().toISOString(),
          isSharedWithClient: input.isSharedWithClient,
        };

        const audit: MemoryAuditEntry = {
          id: `aud-${Date.now()}`,
          businessId: prev.workspace.id,
          clientId: input.clientId,
          actorName: activeUser.name,
          actorRole: activeUser.role,
          operation: "retain",
          bankId: prev.workspace.hindsightBankId,
          status: "success",
          summary: `Retained ${input.category} from ${input.channel} (${targetClient?.name ?? "Client"})`,
          latencyMs: 184,
          createdAt: new Date().toISOString(),
        };

        const updatedClients = prev.clients.map((c) => {
          if (c.id !== input.clientId) return c;
          const next = { ...c, lastInteractionAt: now };
          if (input.category === "preference") {
            next.historicalPreferences = previousText
              ? [previousText, ...c.historicalPreferences]
              : c.historicalPreferences;
            next.currentPreferences = [input.content.trim(), ...c.currentPreferences.slice(0, 2)];
          } else if (input.category === "requirement") {
            next.keyRequirements = [input.content.trim(), ...c.keyRequirements.slice(0, 4)];
          } else if (input.category === "decision") {
            next.recentDecisions = [input.content.trim(), ...c.recentDecisions.slice(0, 4)];
          } else if (input.category === "budget") {
            const match = input.content.match(/[₹$][\d,]+/);
            if (match) next.budgetDisplay = match[0];
          }
          return next;
        });

        return {
          ...prev,
          clients: updatedClients,
          interactions: [newInteraction, ...prev.interactions],
          memories: [newMemory, ...updatedMemories],
          auditLogs: [audit, ...prev.auditLogs],
        };
      });

      pushToast("Interaction saved to local demo memory", "emerald");
      return newInteraction;
    },
    [state.workspace.id, activeUser, pushToast]
  );

  const uploadDocument: ClientMindContextValue["uploadDocument"] = useCallback(
    (input) => {
      const duplicate = findDuplicateDocument(
        state.documents,
        input.clientId,
        input.fileName,
        input.fileSizeLabel,
        input.extractedText
      );
      if (duplicate) {
        pushToast(
          `Duplicate document blocked: "${input.fileName}" is already queued or verified for this client.`,
          "amber"
        );
        return null;
      }

      const doc: DocumentRecord = {
        id: `doc-${Date.now()}`,
        businessId: state.workspace.id,
        clientId: input.clientId,
        fileName: input.fileName,
        fileType: input.fileType,
        fileSizeLabel: input.fileSizeLabel,
        uploadedByName: activeUser.name,
        uploadedAt: new Date().toISOString(),
        extractionStatus: "extracted",
        extractedText: input.extractedText,
        extractedFacts: [],
        isSharedWithClient: false,
      };
      setState((prev) => ({ ...prev, documents: [doc, ...prev.documents] }));
      pushToast(`Queued ${input.fileName} — awaiting staff review`, "amber");
      return doc;
    },
    [state.documents, state.workspace.id, activeUser.name, pushToast]
  );

  const approveDocument = useCallback(
    (docId: string, verifiedText: string, shareWithClient: boolean) => {
      const targetDoc = state.documents.find((d) => d.id === docId);
      if (!targetDoc || targetDoc.extractionStatus === "verified" || !verifiedText.trim()) return;
      const now = new Date().toISOString();
      const memId = `mem-doc-${Date.now()}`;

      setState((prev) => {
        if (!prev.documents.some(d => d.id === docId && d.extractionStatus !== "verified")) return prev;
        const mem: MemoryUnit = {
          id: memId,
          businessId: prev.workspace.id,
          clientId: targetDoc.clientId,
          bankId: prev.workspace.hindsightBankId,
          category: "requirement",
          factType: "world",
          text: verifiedText.trim(),
          status: "active",
          confidence: 0.99,
          sourceType: "document",
          documentId: docId,
          tags: [
            `client:${targetDoc.clientId}`,
            "category:requirement",
            "source:document",
            ...(shareWithClient ? ["portal_visible:true"] : []),
          ],
          occurredAt: now,
          retainedAt: now,
          isSharedWithClient: shareWithClient,
        };
        const audit: MemoryAuditEntry = {
          id: `aud-${Date.now()}`,
          businessId: prev.workspace.id,
          clientId: targetDoc.clientId,
          actorName: activeUser.name,
          actorRole: activeUser.role,
          operation: "retain",
          bankId: prev.workspace.hindsightBankId,
          status: "success",
          summary: `Verified & retained document ${targetDoc.fileName}`,
          latencyMs: 225,
          createdAt: now,
        };
        return {
          ...prev,
          documents: prev.documents.map((d) =>
            d.id === docId
              ? {
                  ...d,
                  extractedText: verifiedText,
                  extractionStatus: "verified",
                  verifiedByName: activeUser.name,
                  verifiedAt: now,
                  isSharedWithClient: shareWithClient,
                }
              : d
          ),
          memories: [mem, ...prev.memories],
          auditLogs: [audit, ...prev.auditLogs],
        };
      });
      pushToast(`Verified & retained ${targetDoc.fileName} in local demo memory`, "emerald");
    },
    [state.documents, activeUser, pushToast]
  );

  const askAssistant = useCallback(
    (clientId: string, query: string) => {
      const client = state.clients.find((c) => c.id === clientId);
      if (!client) return;
      const result = runLocalHindsightQuery(
        query,
        client,
        state.memories,
        state.interactions,
        state.commitments
      );
      const now = new Date().toISOString();
      const userMsg: AssistantMessage = {
        id: `msg-u-${Date.now()}`,
        role: "user",
        mode: result.mode,
        content: query,
        evidence: [],
        timestamp: now,
      };
      const aiMsg: AssistantMessage = {
        id: `msg-a-${Date.now() + 1}`,
        role: "assistant",
        mode: result.mode,
        content: result.answer,
        genericLlmComparison: result.genericComparison,
        evidence: result.evidence,
        timestamp: now,
      };
      const audit: MemoryAuditEntry = {
        id: `aud-${Date.now()}`,
        businessId: state.workspace.id,
        clientId,
        actorName: activeUser.name,
        actorRole: activeUser.role,
        operation: result.mode,
        bankId: state.workspace.hindsightBankId,
        status: "success",
        summary: `${result.mode.toUpperCase()}: ${query.slice(0, 90)}`,
        latencyMs: result.mode === "reflect" ? 390 : 155,
        createdAt: now,
      };
      setState((prev) => ({
        ...prev,
        assistantThreads: {
          ...prev.assistantThreads,
          [clientId]: [...(prev.assistantThreads[clientId] ?? []), userMsg, aiMsg],
        },
        auditLogs: [audit, ...prev.auditLogs],
      }));
    },
    [state.clients, state.memories, state.interactions, state.commitments, state.workspace, activeUser]
  );

  const generateContent = useCallback(
    (clientId: string, kind: ContentDraftKind, extraPrompt: string) => {
      const client = state.clients.find((c) => c.id === clientId);
      if (!client) return;
      const draft = generatePersonalizedDraft(
        kind,
        client,
        state.memories,
        state.commitments,
        extraPrompt
      );
      const now = new Date().toISOString();
      const userMsg: AssistantMessage = {
        id: `msg-du-${Date.now()}`,
        role: "user",
        mode: "draft",
        content: `Generate ${kind}${extraPrompt ? `: ${extraPrompt}` : ""}`,
        evidence: [],
        timestamp: now,
      };
      const aiMsg: AssistantMessage = {
        id: `msg-da-${Date.now() + 1}`,
        role: "assistant",
        mode: "draft",
        draftTitle: draft.title,
        content: draft.body,
        evidence: draft.evidence,
        requiresApproval: true,
        approved: false,
        timestamp: now,
      };
      setState((prev) => ({
        ...prev,
        assistantThreads: {
          ...prev.assistantThreads,
          [clientId]: [...(prev.assistantThreads[clientId] ?? []), userMsg, aiMsg],
        },
      }));
      pushToast(`Generated personalized ${kind} draft (approval required before send)`, "indigo");
    },
    [state.clients, state.memories, state.commitments, pushToast]
  );

  const approveAssistantDraft = useCallback(
    (clientId: string, messageId: string) => {
      setState((prev) => ({
        ...prev,
        assistantThreads: {
          ...prev.assistantThreads,
          [clientId]: (prev.assistantThreads[clientId] ?? []).map((m) =>
            m.id === messageId ? { ...m, approved: true } : m
          ),
        },
      }));
      pushToast("Draft approved for outbound communication", "emerald");
    },
    [pushToast]
  );

  const correctMemory = useCallback(
    (memoryId: string, newText: string, reason: string) => {
      const target = state.memories.find((m) => m.id === memoryId);
      if (!target || !newText.trim()) return;
      const now = new Date().toISOString();
      const correctedUnit: MemoryUnit = {
        ...target,
        id: `mem-corr-${Date.now()}`,
        text: newText.trim(),
        previousText: target.text,
        status: "active",
        confidence: 1.0,
        retainedAt: now,
      };
      const audit: MemoryAuditEntry = {
        id: `aud-${Date.now()}`,
        businessId: state.workspace.id,
        clientId: target.clientId,
        actorName: activeUser.name,
        actorRole: activeUser.role,
        operation: "correct",
        bankId: state.workspace.hindsightBankId,
        status: "success",
        summary: `Corrected memory ${memoryId}: ${reason || "Manual verification"}`,
        latencyMs: 145,
        createdAt: now,
      };
      setState((prev) => ({
        ...prev,
        clients: prev.clients.map(client => {
          if (client.id !== target.clientId) return client;
          const replace = (values: string[]) => values.map(v => v === target.text ? newText.trim() : v);
          return {
            ...client,
            currentPreferences: replace(client.currentPreferences),
            keyRequirements: replace(client.keyRequirements),
            budgetDisplay: client.budgetDisplay === target.text ? newText.trim() : client.budgetDisplay,
          };
        }),
        memories: [
          correctedUnit,
          ...prev.memories.map((m) =>
            m.id === memoryId ? { ...m, status: "corrected" as const } : m
          ),
        ],
        auditLogs: [audit, ...prev.auditLogs],
      }));
      pushToast("Memory corrected while preserving historical record", "emerald");
    },
    [state.memories, state.workspace, activeUser, pushToast]
  );

  const deleteMemory = useCallback(
    (memoryId: string) => {
      const target = state.memories.find((m) => m.id === memoryId);
      if (!target) return;
      const audit: MemoryAuditEntry = {
        id: `aud-${Date.now()}`,
        businessId: state.workspace.id,
        clientId: target.clientId,
        actorName: activeUser.name,
        actorRole: activeUser.role,
        operation: "delete",
        bankId: state.workspace.hindsightBankId,
        status: "success",
        summary: `Deleted memory ${memoryId} under retention policy`,
        latencyMs: 120,
        createdAt: new Date().toISOString(),
      };
      setState((prev) => ({
        ...prev,
        memories: prev.memories.filter((m) => m.id !== memoryId),
        auditLogs: [audit, ...prev.auditLogs],
      }));
      pushToast("Memory removed under retention workflow", "amber");
    },
    [state.memories, state.workspace, activeUser, pushToast]
  );

  const createCommitment: ClientMindContextValue["createCommitment"] = useCallback(
    (input) => {
      const record: CommitmentRecord = {
        id: `com-${Date.now()}`,
        businessId: state.workspace.id,
        clientId: input.clientId,
        title: input.title.trim(),
        description: input.description.trim(),
        type: input.type,
        status: input.requiresApproval ? "awaiting_approval" : "pending",
        dueDate: input.dueDate || new Date(Date.now() + 86400000 * 3).toISOString(),
        assignedToId: activeUser.id,
        requiresApproval: input.requiresApproval,
        draftPreview: input.draftPreview,
        outboundChannel: input.requiresApproval ? "email" : undefined,
        isSharedWithClient: input.isSharedWithClient,
      };
      setState((prev) => ({ ...prev, commitments: [record, ...prev.commitments] }));
      pushToast("Commitment added to tracker", "emerald");
    },
    [state.workspace.id, activeUser.id, pushToast]
  );

  const updateCommitmentStatus = useCallback(
    (commitmentId: string, status: CommitmentStatus) => {
      setState((prev) => ({
        ...prev,
        commitments: prev.commitments.map((c) =>
          c.id === commitmentId ? { ...c, status } : c
        ),
      }));
      pushToast(`Commitment marked ${status.replace("_", " ")}`, "indigo");
    },
    [pushToast]
  );

  const approveCommitmentOutbound = useCallback(
    (commitmentId: string) => {
      const now = new Date().toISOString();
      setState((prev) => ({
        ...prev,
        commitments: prev.commitments.map((c) =>
          c.id === commitmentId
            ? {
                ...c,
                status: "approved",
                approvedByName: activeUser.name,
                approvedAt: now,
              }
            : c
        ),
      }));
      pushToast("External communication approved by human reviewer", "emerald");
    },
    [activeUser.name, pushToast]
  );

  const inviteMember: ClientMindContextValue["inviteMember"] = useCallback(
    (input) => {
      const memberId = `usr-${Date.now()}`;
      const newMember: TeamMember = {
        id: memberId,
        name: input.name.trim() || input.email.split("@")[0],
        email: input.email.trim().toLowerCase(),
        role: input.role,
        title: input.title.trim() || (input.role === "employee" ? "Account Specialist" : "Client Portal Member"),
        status: "active",
        avatarColor:
          input.role === "employee"
            ? "from-cyan-500 to-indigo-600"
            : "from-amber-500 to-rose-500",
        clientId: input.role === "client" ? input.clientId : undefined,
      };
      setState((prev) => ({
        ...prev,
        team: [...prev.team, newMember],
        clients:
          input.role === "client" && input.clientId
            ? prev.clients.map((c) =>
                c.id === input.clientId ? { ...c, portalUserId: memberId } : c
              )
            : prev.clients,
      }));
      const demoToken = `cm_inv_${Math.random().toString(36).slice(2, 14)}`;
      pushToast(`Invited ${newMember.email} as ${input.role}`, "emerald");
      return demoToken;
    },
    [pushToast]
  );

  const toggleMemberStatus = useCallback(
    (memberId: string) => {
      setState((prev) => ({
        ...prev,
        team: prev.team.map((m) =>
          m.id === memberId && m.role !== "owner"
            ? { ...m, status: m.status === "active" ? "suspended" : "active" }
            : m
        ),
      }));
      pushToast("Member access status updated", "amber");
    },
    [pushToast]
  );

  const toggleClientAssignment = useCallback(
    (clientId: string, employeeId: string) => {
      setState((prev) => ({
        ...prev,
        clients: prev.clients.map((c) => {
          if (c.id !== clientId) return c;
          const exists = c.assignedEmployeeIds.includes(employeeId);
          return {
            ...c,
            assignedEmployeeIds: exists
              ? c.assignedEmployeeIds.filter((id) => id !== employeeId)
              : [...c.assignedEmployeeIds, employeeId],
          };
        }),
      }));
      pushToast("Updated client assignment permissions", "indigo");
    },
    [pushToast]
  );

  const value: ClientMindContextValue = {
    ...state,
    workspace: effectiveWorkspace,
    activeUser,
    activeRole,
    visibleClients,
    visibleInteractions,
    visibleDocuments,
    visibleMemories,
    visibleCommitments,
    visibleAuditLogs,
    toasts,
    dismissToast,
    pushToast,
    switchActiveUser,
    dismissOnboarding,
    resetDemoData,
    updateWorkspace,
    createClient,
    updateClient,
    archiveClient,
    restoreClient,
    logInteraction,
    uploadDocument,
    approveDocument,
    askAssistant,
    generateContent,
    approveAssistantDraft,
    correctMemory,
    deleteMemory,
    createCommitment,
    updateCommitmentStatus,
    approveCommitmentOutbound,
    inviteMember,
    toggleMemberStatus,
    toggleClientAssignment,
  };

  // Link pages consume a URL fragment once. Session restoration or account
  // switching must not unmount them after the fragment has been cleared.
  const scope = pathname === "/join" || pathname === "/reset-password"
    ? pathname
    : auth.isDemoMode ? activeUser.id : (auth.activeWorkspace?.business_id ?? "live");
  return <ClientMindContext.Provider value={value}>{hydrated ? <div key={scope}>{children}</div> : <p role="status" className="p-6">Loading workspace...</p>}</ClientMindContext.Provider>;
}

export function useClientMind() {
  const ctx = useContext(ClientMindContext);
  if (!ctx) {
    throw new Error("useClientMind must be used inside ClientMindProvider");
  }
  return ctx;
}
