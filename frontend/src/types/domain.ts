export type UserRole = "owner" | "employee" | "client";

export type ClientStatus = "active" | "inactive" | "archived";

export type MemoryCategory =
  | "identity"
  | "company"
  | "budget"
  | "preference"
  | "requirement"
  | "feedback"
  | "complaint"
  | "decision"
  | "commitment"
  | "communication"
  | "opportunity";

export type InteractionChannel =
  | "meeting"
  | "whatsapp"
  | "email"
  | "call"
  | "feedback"
  | "requirement"
  | "document"
  | "portal"
  | "notes";

export type CommitmentType = "promise" | "deadline" | "approval" | "follow_up";

export type CommitmentStatus =
  | "pending"
  | "in_progress"
  | "awaiting_approval"
  | "approved"
  | "completed"
  | "cancelled";

export type DocumentStatus = "pending" | "extracted" | "verified" | "failed";

export interface BusinessWorkspace {
  id: string;
  name: string;
  slug: string;
  industry: string;
  hindsightBankId: string;
  retentionDays: number;
  plan: string;
}

export interface TeamMember {
  id: string;
  name: string;
  email: string;
  role: UserRole;
  title: string;
  status: "active" | "suspended";
  avatarColor: string;
  clientId?: string; // linked client record for role === "client"
}

export interface ClientProfile {
  id: string;
  businessId: string;
  name: string;
  companyName: string;
  email: string;
  phone: string;
  industry: string;
  status: ClientStatus;
  budgetDisplay: string;
  healthScore: number;
  tags: string[];
  assignedEmployeeIds: string[];
  portalUserId?: string;
  internalNotes: string;
  currentPreferences: string[];
  historicalPreferences: string[];
  keyRequirements: string[];
  recentDecisions: string[];
  lastInteractionAt: string;
  createdAt: string;
}

export interface InteractionRecord {
  id: string;
  businessId: string;
  clientId: string;
  channel: InteractionChannel;
  category: MemoryCategory;
  title: string;
  content: string;
  occurredAt: string;
  createdByName: string;
  isSharedWithClient: boolean;
  hindsightStatus: "retained" | "pending" | "failed";
  hindsightOperationId: string;
  extractedSummary: string[];
}

export interface DocumentRecord {
  id: string;
  businessId: string;
  clientId: string;
  fileName: string;
  fileType: "pdf" | "docx" | "txt";
  fileSizeLabel: string;
  uploadedByName: string;
  uploadedAt: string;
  extractionStatus: DocumentStatus;
  extractedText: string;
  extractedFacts: { category: MemoryCategory; text: string }[];
  verifiedByName?: string;
  verifiedAt?: string;
  isSharedWithClient: boolean;
}

export interface MemoryUnit {
  id: string;
  businessId: string;
  clientId: string;
  bankId: string;
  category: MemoryCategory;
  factType: "world" | "experience" | "observation";
  text: string;
  previousText?: string;
  status: "active" | "superseded" | "corrected";
  confidence: number;
  sourceType: "manual" | "document" | "portal";
  interactionId?: string;
  documentId?: string;
  tags: string[];
  occurredAt: string;
  retainedAt: string;
  isSharedWithClient: boolean;
}

export interface MemoryAuditEntry {
  id: string;
  businessId: string;
  clientId?: string;
  actorName: string;
  actorRole: UserRole;
  operation: "create_bank" | "retain" | "recall" | "reflect" | "correct" | "delete";
  bankId: string;
  status: "success" | "denied" | "failed";
  summary: string;
  latencyMs: number;
  createdAt: string;
}

export interface CommitmentRecord {
  id: string;
  businessId: string;
  clientId: string;
  title: string;
  description: string;
  type: CommitmentType;
  status: CommitmentStatus;
  dueDate: string;
  assignedToId: string;
  requiresApproval: boolean;
  approvedByName?: string;
  approvedAt?: string;
  sourceInteractionId?: string;
  outboundChannel?: "email" | "whatsapp" | "portal";
  draftPreview?: string;
  isSharedWithClient: boolean;
}

export interface AssistantEvidence {
  memoryId: string;
  text: string;
  category: MemoryCategory;
  occurredAt: string;
  sourceLabel: string;
  status: "active" | "superseded" | "corrected";
}

export interface AssistantMessage {
  id: string;
  role: "user" | "assistant";
  mode: "recall" | "reflect" | "draft";
  content: string;
  genericLlmComparison?: string;
  evidence: AssistantEvidence[];
  timestamp: string;
  draftTitle?: string;
  requiresApproval?: boolean;
  approved?: boolean;
}

export interface MonthlyMetric {
  month: string;
  interactions: number;
  memoriesRetained: number;
  preferenceShifts: number;
}
