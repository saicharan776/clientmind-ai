import { apiFetch } from "@/lib/api/client";
import type {
  DecisionOutcome,
  MilestoneResponse,
  ProjectDetailResponse,
  ProjectFeedbackResponse,
  ProjectResponse,
  ProjectStaffResponse,
  TaskResponse,
} from "@/types/api";

export function listProjectsApi(fetchImpl?: typeof fetch): Promise<ProjectResponse[]> {
  return apiFetch<ProjectResponse[]>("/projects", { method: "GET" }, fetchImpl);
}

export function createProjectApi(
  payload: {
    client_id: string;
    title: string;
    description?: string | null;
    due_at?: string | null;
    publish_to_client?: boolean;
  },
  fetchImpl?: typeof fetch
): Promise<ProjectResponse> {
  return apiFetch<ProjectResponse>(
    "/projects",
    { method: "POST", body: JSON.stringify(payload) },
    fetchImpl
  );
}

export function decideProjectApi(
  projectId: string,
  decision: "approve" | "reject",
  reason?: string | null,
  fetchImpl?: typeof fetch
): Promise<ProjectResponse> {
  return apiFetch<ProjectResponse>(
    `/projects/${encodeURIComponent(projectId)}/decision`,
    { method: "POST", body: JSON.stringify({ decision, reason: reason ?? null }) },
    fetchImpl
  );
}

export function updateProjectApi(
  projectId: string,
  payload: {
    title?: string;
    description?: string;
    state?: "active" | "closed" | "archived";
    is_published_to_client?: boolean;
    published_summary?: string;
  },
  fetchImpl?: typeof fetch
): Promise<ProjectResponse> {
  return apiFetch<ProjectResponse>(
    `/projects/${encodeURIComponent(projectId)}`,
    { method: "PATCH", body: JSON.stringify(payload) },
    fetchImpl
  );
}

export function getProjectDetailApi(
  projectId: string,
  fetchImpl?: typeof fetch
): Promise<ProjectDetailResponse> {
  return apiFetch<ProjectDetailResponse>(
    `/projects/${encodeURIComponent(projectId)}`,
    { method: "GET" },
    fetchImpl
  );
}

export function assignProjectStaffApi(
  projectId: string,
  userId: string,
  fetchImpl?: typeof fetch
): Promise<ProjectStaffResponse> {
  return apiFetch<ProjectStaffResponse>(
    `/projects/${encodeURIComponent(projectId)}/staff`,
    { method: "POST", body: JSON.stringify({ user_id: userId }) },
    fetchImpl
  );
}

export function removeProjectStaffApi(
  projectId: string,
  userId: string,
  fetchImpl?: typeof fetch
): Promise<void> {
  return apiFetch<void>(
    `/projects/${encodeURIComponent(projectId)}/staff/${encodeURIComponent(userId)}`,
    { method: "DELETE" },
    fetchImpl
  );
}

export function createMilestoneApi(
  projectId: string,
  payload: { title: string; due_at: string; publish_to_client?: boolean },
  fetchImpl?: typeof fetch
): Promise<MilestoneResponse> {
  return apiFetch<MilestoneResponse>(
    `/projects/${encodeURIComponent(projectId)}/milestones`,
    { method: "POST", body: JSON.stringify(payload) },
    fetchImpl
  );
}

export function createTaskApi(
  projectId: string,
  payload: {
    title: string;
    description?: string | null;
    publish_to_client?: boolean;
    parent_id?: string | null;
    milestone_id?: string | null;
    assignee?: string | null;
    due_at?: string | null;
  },
  fetchImpl?: typeof fetch
): Promise<TaskResponse> {
  return apiFetch<TaskResponse>(
    `/projects/${encodeURIComponent(projectId)}/tasks`,
    { method: "POST", body: JSON.stringify(payload) },
    fetchImpl
  );
}

export function decideTaskProposalApi(
  projectId: string,
  taskId: string,
  payload: { decision: "approve" | "reject"; assignee?: string | null; reason?: string | null },
  fetchImpl?: typeof fetch
): Promise<TaskResponse> {
  return apiFetch<TaskResponse>(
    `/projects/${encodeURIComponent(projectId)}/tasks/${encodeURIComponent(taskId)}/proposal-decision`,
    { method: "POST", body: JSON.stringify(payload) },
    fetchImpl
  );
}

export function assignTaskApi(
  projectId: string,
  taskId: string,
  assignee: string,
  fetchImpl?: typeof fetch
): Promise<TaskResponse> {
  return apiFetch<TaskResponse>(
    `/projects/${encodeURIComponent(projectId)}/tasks/${encodeURIComponent(taskId)}/assign`,
    { method: "POST", body: JSON.stringify({ assignee }) },
    fetchImpl
  );
}

export function startTaskApi(
  projectId: string,
  taskId: string,
  fetchImpl?: typeof fetch
): Promise<TaskResponse> {
  return apiFetch<TaskResponse>(
    `/projects/${encodeURIComponent(projectId)}/tasks/${encodeURIComponent(taskId)}/start`,
    { method: "POST" },
    fetchImpl
  );
}

export function submitTaskApi(
  projectId: string,
  taskId: string,
  workSummary: string,
  fetchImpl?: typeof fetch
): Promise<TaskResponse> {
  return apiFetch<TaskResponse>(
    `/projects/${encodeURIComponent(projectId)}/tasks/${encodeURIComponent(taskId)}/submit`,
    { method: "POST", body: JSON.stringify({ work_summary: workSummary }) },
    fetchImpl
  );
}

export function reviewTaskApi(
  projectId: string,
  taskId: string,
  outcome: DecisionOutcome,
  reason?: string | null,
  fetchImpl?: typeof fetch
): Promise<TaskResponse> {
  return apiFetch<TaskResponse>(
    `/projects/${encodeURIComponent(projectId)}/tasks/${encodeURIComponent(taskId)}/review`,
    { method: "POST", body: JSON.stringify({ outcome, reason: reason ?? null }) },
    fetchImpl
  );
}

export function completeTaskApi(
  projectId: string,
  taskId: string,
  fetchImpl?: typeof fetch
): Promise<TaskResponse> {
  return apiFetch<TaskResponse>(
    `/projects/${encodeURIComponent(projectId)}/tasks/${encodeURIComponent(taskId)}/complete`,
    { method: "POST" },
    fetchImpl
  );
}

export function submitProjectFeedbackApi(
  projectId: string,
  rating: number,
  comment?: string | null,
  fetchImpl?: typeof fetch
): Promise<ProjectFeedbackResponse> {
  return apiFetch<ProjectFeedbackResponse>(
    `/projects/${encodeURIComponent(projectId)}/feedback`,
    { method: "POST", body: JSON.stringify({ rating, comment: comment ?? null }) },
    fetchImpl
  );
}
