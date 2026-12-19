"use client";

import React, { FormEvent, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import {
  CheckCircle2,
  ClipboardCheck,
  Columns3,
  List,
  Milestone,
  Play,
  Plus,
  Send,
  Star,
  UserPlus,
} from "lucide-react";
import { useAuthSession } from "@/hooks/useAuthSession";
import { ApiError } from "@/lib/api/client";
import {
  assignProjectStaffApi,
  completeTaskApi,
  createMilestoneApi,
  createTaskApi,
  getProjectDetailApi,
  reviewTaskApi,
  startTaskApi,
  submitProjectFeedbackApi,
  submitTaskApi,
  updateProjectApi,
} from "@/lib/api/projects";
import { listEmployeeProfiles } from "@/lib/api/team";
import type {
  EmployeeProfileResponse,
  ProjectDetailResponse,
  TaskResponse,
} from "@/types/api";
import { Badge } from "@/components/ui/Badge";
import { formatUtcDate } from "@/lib/format";

export default function ProjectDetailPage() {
  const params = useParams<{ id: string }>();
  const projectId = params?.id ?? "";
  const auth = useAuthSession();
  const ws = auth.activeWorkspace;
  const isClient = ws?.role === "client";
  const isAdmin = Boolean(
    ws?.is_founder ||
      ws?.role === "owner" ||
      (ws?.access_kind === "admin" && ws?.capabilities?.includes("projects"))
  );
  const canPublish = isAdmin && (ws?.role === "owner" || ws?.capabilities?.includes("publish"));
  const canCreate = isAdmin || (ws?.role === "employee" && ws.access_kind !== "admin");
  const canReview = Boolean(
    ws?.is_founder ||
      ws?.role === "owner" ||
      (ws?.access_kind === "admin" && ws?.capabilities?.includes("review"))
  );
  const canAssign = Boolean(
    ws?.is_founder ||
      ws?.role === "owner" ||
      (ws?.access_kind === "admin" && ws?.capabilities?.includes("assign"))
  );

  const [detail, setDetail] = useState<ProjectDetailResponse | null>(null);
  const [employees, setEmployees] = useState<EmployeeProfileResponse[]>([]);
  const [viewMode, setViewMode] = useState<"list" | "board">("list");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // New task form
  const [publishTask, setPublishTask] = useState(false);
  const [taskTitle, setTaskTitle] = useState("");
  const [taskParentId, setTaskParentId] = useState("");
  const [taskMilestoneId, setTaskMilestoneId] = useState("");
  const [taskAssignee, setTaskAssignee] = useState("");

  // Milestone form
  const [msTitle, setMsTitle] = useState("");
  const [msDue, setMsDue] = useState("");

  // Staff assign
  const [staffUserId, setStaffUserId] = useState("");

  // Submission & review modals
  const [submitTarget, setSubmitTarget] = useState<TaskResponse | null>(null);
  const [workSummary, setWorkSummary] = useState("");
  const [reviewTarget, setReviewTarget] = useState<TaskResponse | null>(null);
  const [reviewReason, setReviewReason] = useState("");

  // Client feedback
  const [rating, setRating] = useState(5);
  const [comment, setComment] = useState("");

  const load = useCallback(async () => {
    if (!projectId || !ws) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const d = await getProjectDetailApi(projectId);
      setDetail(d);
      if (canAssign && ws.business_id) {
        try {
          const emp = await listEmployeeProfiles(ws.business_id);
          setEmployees(emp);
          if (emp.length > 0 && !staffUserId) setStaffUserId(emp[0].user_id);
        } catch {
          setEmployees([]);
        }
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load project");
    } finally {
      setLoading(false);
    }
  }, [projectId, ws, canAssign, staffUserId]);

  useEffect(() => {
    void load();
  }, [load]);

  if (loading && !detail) {
    return <p className="p-8 text-center text-sm text-slate-500">Loading project...</p>;
  }

  if (!detail) {
    return (
      <div className="rounded-2xl border border-rose-200 bg-rose-50 p-6 text-sm text-rose-800">
        {error ?? "Project unavailable."}
      </div>
    );
  }

  const { project, staff, milestones, tasks } = detail;

  async function handleCreateTask(e: FormEvent) {
    e.preventDefault();
    if (!taskTitle.trim()) return;
    setError(null);
    setNotice(null);
    try {
      await createTaskApi(projectId, {
        title: taskTitle.trim(),
        publish_to_client: Boolean(canPublish && publishTask),
        parent_id: taskParentId || null,
        milestone_id: taskMilestoneId || null,
        assignee: isAdmin && canAssign ? taskAssignee || null : null,
      });
      setPublishTask(false);
      setTaskTitle("");
      setNotice(isAdmin ? "Task created." : "Task proposal submitted for admin approval.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to create task");
    }
  }

  async function handleCreateMilestone(e: FormEvent) {
    e.preventDefault();
    if (!msTitle.trim() || !msDue) return;
    setError(null);
    try {
      await createMilestoneApi(projectId, {
        title: msTitle.trim(),
        due_at: new Date(msDue).toISOString(),
        publish_to_client: Boolean(canPublish),
      });
      setMsTitle("");
      setMsDue("");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to add milestone");
    }
  }

  async function handleAddStaff(e: FormEvent) {
    e.preventDefault();
    if (!staffUserId) return;
    setError(null);
    try {
      await assignProjectStaffApi(projectId, staffUserId);
      setNotice("Staff member enrolled on project.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to enroll staff");
    }
  }

  async function handleTogglePublish() {
    setError(null);
    try {
      await updateProjectApi(projectId, {
        is_published_to_client: !project.published_at,
      });
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to update publication state");
    }
  }

  async function handleSubmitWork() {
    if (!submitTarget || !workSummary.trim()) return;
    setError(null);
    try {
      await submitTaskApi(projectId, submitTarget.id, workSummary.trim());
      setSubmitTarget(null);
      setWorkSummary("");
      setNotice("Submission sent for mandatory admin review.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to submit task");
    }
  }

  async function handleReview(outcome: "approved" | "changes_requested") {
    if (!reviewTarget) return;
    setError(null);
    try {
      await reviewTaskApi(projectId, reviewTarget.id, outcome, reviewReason.trim() || null);
      setReviewTarget(null);
      setReviewReason("");
      setNotice(`Task marked ${outcome.replace("_", " ")}.`);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Review failed");
    }
  }

  async function handleFeedback(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await submitProjectFeedbackApi(projectId, rating, comment.trim() || null);
      setNotice("Thank you! Your project rating has been recorded.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to submit feedback");
    }
  }

  const columns: Array<{ key: string; label: string; states: string[] }> = [
    { key: "open", label: "Pending / Assigned", states: ["proposed", "pending", "assigned"] },
    { key: "active", label: "In Progress / Changes", states: ["in_progress", "changes_requested"] },
    { key: "review", label: "Submitted Review", states: ["submitted", "approved"] },
    { key: "done", label: "Completed", states: ["completed"] },
  ];

  return (
    <div className="animate-fade-in space-y-6">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <Link href="/projects" className="text-xs font-semibold text-indigo-600 hover:underline">
            &larr; All Projects
          </Link>
          <div className="mt-1 flex items-center gap-2">
            <h1 className="text-2xl font-bold text-slate-900">{project.title}</h1>
            <Badge variant={project.state === "active" ? "emerald" : "amber"}>
              {project.state}
            </Badge>
          </div>
          <p className="mt-1 text-xs text-slate-500">
            Client: <strong>{project.client_name ?? project.client_id}</strong> · Leaf
            Progress: <strong>{project.progress_percent}%</strong> ({project.leaf_tasks_completed}
            /{project.leaf_tasks_total} leaf tasks)
          </p>
        </div>
        <div className="flex items-center gap-2">
          {canPublish && ["active", "closed"].includes(project.state) ? (
            <button
              type="button"
              onClick={() => void handleTogglePublish()}
              className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
            >
              {project.published_at ? "Unpublish from Client" : "Publish to Client Portal"}
            </button>
          ) : null}
          <div className="inline-flex rounded-xl border border-slate-200 bg-white p-1">
            <button
              type="button"
              onClick={() => setViewMode("list")}
              className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-xs font-semibold ${
                viewMode === "list" ? "bg-slate-900 text-white" : "text-slate-600"
              }`}
            >
              <List className="h-3.5 w-3.5" /> List
            </button>
            <button
              type="button"
              onClick={() => setViewMode("board")}
              className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-xs font-semibold ${
                viewMode === "board" ? "bg-slate-900 text-white" : "text-slate-600"
              }`}
            >
              <Columns3 className="h-3.5 w-3.5" /> Board
            </button>
          </div>
        </div>
      </div>

      {error ? (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
          {error}
        </div>
      ) : null}
      {notice ? (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
          {notice}
        </div>
      ) : null}

      {/* Milestones & Staff */}
      <div className="grid gap-6 lg:grid-cols-2">
        <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
            <Milestone className="h-4 w-4 text-indigo-600" />
            Milestones ({milestones.length})
          </h2>
          <div className="mt-3 space-y-2">
            {milestones.map((m) => (
              <div
                key={m.id}
                className="flex items-center justify-between rounded-xl border border-slate-100 bg-slate-50 px-3 py-2 text-xs"
              >
                <span className="font-semibold text-slate-900">{m.title}</span>
                <span className="text-slate-500">{formatUtcDate(m.due_at)}</span>
              </div>
            ))}
          </div>
          {isAdmin ? (
            <form onSubmit={handleCreateMilestone} className="mt-3 flex flex-wrap gap-2">
              <input
                required
                value={msTitle}
                onChange={(e) => setMsTitle(e.target.value)}
                placeholder="Milestone title"
                className="flex-1 rounded-xl border border-slate-200 px-3 py-1.5 text-xs"
              />
              <input
                type="date"
                required
                value={msDue}
                onChange={(e) => setMsDue(e.target.value)}
                className="rounded-xl border border-slate-200 px-2.5 py-1.5 text-xs"
              />
              <button
                type="submit"
                className="rounded-xl bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white"
              >
                Add
              </button>
            </form>
          ) : null}
        </section>

        {isClient ? (
          <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
              <Star className="h-4 w-4 text-amber-500" />
              Rate Project Delivery
            </h2>
            <form onSubmit={handleFeedback} className="mt-3 space-y-3">
              <select
                value={rating}
                onChange={(e) => setRating(Number(e.target.value))}
                className="w-full rounded-xl border border-slate-200 px-3 py-2 text-xs"
              >
                {[5, 4, 3, 2, 1].map((n) => (
                  <option key={n} value={n}>
                    {n} / 5 Stars
                  </option>
                ))}
              </select>
              <input
                value={comment}
                onChange={(e) => setComment(e.target.value)}
                placeholder="Share your experience with delivery..."
                className="w-full rounded-xl border border-slate-200 px-3 py-2 text-xs"
              />
              <button
                type="submit"
                className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white"
              >
                Submit Feedback
              </button>
            </form>
          </section>
        ) : (
          <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
              <UserPlus className="h-4 w-4 text-teal-600" />
              Enrolled Project Staff ({staff.length})
            </h2>
            <div className="mt-3 flex flex-wrap gap-2">
              {staff.map((s) => (
                <Badge key={s.user_id} variant="teal">
                  {s.full_name} ({s.staff_role})
                </Badge>
              ))}
            </div>
            {canAssign && employees.length > 0 ? (
              <form onSubmit={handleAddStaff} className="mt-3 flex gap-2">
                <select
                  value={staffUserId}
                  onChange={(e) => setStaffUserId(e.target.value)}
                  className="flex-1 rounded-xl border border-slate-200 px-3 py-1.5 text-xs"
                >
                  {employees.map((em) => (
                    <option key={em.user_id} value={em.user_id}>
                      {em.full_name} ({em.job ?? "Admin"})
                    </option>
                  ))}
                </select>
                <button
                  type="submit"
                  className="rounded-xl bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white"
                >
                  Enroll
                </button>
              </form>
            ) : null}
          </section>
        )}
      </div>

      {/* Add Task Form */}
      {canCreate && project.state === "active" ? (
        <form
          onSubmit={handleCreateTask}
          className="flex flex-wrap items-end gap-2 rounded-2xl border border-slate-200 bg-white p-4 shadow-xs"
        >
          <div className="min-w-48 flex-1">
            <label className="mb-1 block text-[11px] font-medium text-slate-600">
              {isAdmin ? "New Task / Subtask" : "Propose Task"}
            </label>
            <input
              required
              value={taskTitle}
              onChange={(e) => setTaskTitle(e.target.value)}
              placeholder="Deliver responsive dashboard layout"
              className="w-full rounded-xl border border-slate-200 px-3 py-2 text-xs"
            />
          </div>
          <div>
            <label className="mb-1 block text-[11px] font-medium text-slate-600">Parent Task</label>
            <select
              value={taskParentId}
              onChange={(e) => setTaskParentId(e.target.value)}
              className="rounded-xl border border-slate-200 px-2.5 py-2 text-xs"
            >
              <option value="">Top-level task</option>
              {tasks.map((t) => (
                <option key={t.id} value={t.id}>
                  Subtask of: {t.title}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="mb-1 block text-[11px] font-medium text-slate-600">Milestone</label>
            <select
              value={taskMilestoneId}
              onChange={(e) => setTaskMilestoneId(e.target.value)}
              className="rounded-xl border border-slate-200 px-2.5 py-2 text-xs"
            >
              <option value="">No milestone</option>
              {milestones.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.title}
                </option>
              ))}
            </select>
          </div>
          {canPublish && (
            <label className="flex items-center gap-2 text-xs">
              <input type="checkbox" checked={publishTask} onChange={e => setPublishTask(e.target.checked)} />
              Share task title and status with client after approval
            </label>
          )}
          {isAdmin && canAssign ? (
            <div>
              <label className="mb-1 block text-[11px] font-medium text-slate-600">Assignee</label>
              <select
                value={taskAssignee}
                onChange={(e) => setTaskAssignee(e.target.value)}
                className="rounded-xl border border-slate-200 px-2.5 py-2 text-xs"
              >
                <option value="">Unassigned (pending)</option>
                {staff.map((s) => (
                  <option key={s.user_id} value={s.user_id}>
                    {s.full_name}
                  </option>
                ))}
              </select>
            </div>
          ) : null}
          <button
            type="submit"
            className="inline-flex items-center gap-1 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white"
          >
            <Plus className="h-3.5 w-3.5" />
            {isAdmin ? "Add Task" : "Propose"}
          </button>
        </form>
      ) : null}

      {/* Task List or Board */}
      {viewMode === "list" ? (
        <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
          <h2 className="text-base font-semibold text-slate-900">Tasks ({tasks.length})</h2>
          <div className="mt-3 space-y-2.5">
            {tasks.map((t) => {
              const isAssignee = t.assignee === auth.user?.id;
              return (
                <div
                  key={t.id}
                  className={`flex flex-col justify-between gap-3 rounded-xl border border-slate-200 p-4 sm:flex-row sm:items-center ${
                    t.parent_id ? "ml-6 bg-slate-50/70" : "bg-white"
                  }`}
                >
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-semibold text-slate-900">{t.title}</span>
                      <Badge variant="indigo">{t.state.replace("_", " ")}</Badge>
                      {t.is_leaf ? (
                        <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] text-slate-600">
                          leaf
                        </span>
                      ) : (
                        <span className="rounded bg-violet-50 px-1.5 py-0.5 text-[10px] text-violet-700">
                          parent group
                        </span>
                      )}
                      {t.revision > 0 ? (
                        <span className="text-[11px] text-slate-500">rev {t.revision}</span>
                      ) : null}
                    </div>
                  </div>
                  {!isClient ? (
                    <div className="flex flex-wrap gap-2">
                      {isAssignee && (t.state === "assigned" || t.state === "changes_requested") ? (
                        <button
                          type="button"
                          onClick={() => void startTaskApi(projectId, t.id).then(load)}
                          className="inline-flex items-center gap-1 rounded-lg bg-slate-900 px-2.5 py-1 text-xs font-semibold text-white"
                        >
                          <Play className="h-3 w-3" /> Start
                        </button>
                      ) : null}
                      {isAssignee &&
                      (t.state === "assigned" ||
                        t.state === "in_progress" ||
                        t.state === "changes_requested") ? (
                        <button
                          type="button"
                          onClick={() => setSubmitTarget(t)}
                          className="inline-flex items-center gap-1 rounded-lg bg-indigo-600 px-2.5 py-1 text-xs font-semibold text-white"
                        >
                          <Send className="h-3 w-3" /> Submit Work
                        </button>
                      ) : null}
                      {canReview && t.state === "submitted" && !isAssignee ? (
                        <button
                          type="button"
                          onClick={() => setReviewTarget(t)}
                          className="inline-flex items-center gap-1 rounded-lg bg-amber-600 px-2.5 py-1 text-xs font-semibold text-white"
                        >
                          <ClipboardCheck className="h-3 w-3" /> Review Submission
                        </button>
                      ) : null}
                      {t.state === "approved" && (isAssignee || isAdmin) ? (
                        <button
                          type="button"
                          onClick={() => void completeTaskApi(projectId, t.id).then(load)}
                          className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-2.5 py-1 text-xs font-semibold text-white"
                        >
                          <CheckCircle2 className="h-3 w-3" /> Complete
                        </button>
                      ) : null}
                    </div>
                  ) : null}
                </div>
              );
            })}
          </div>
        </section>
      ) : (
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
          {columns.map((col) => (
            <div key={col.key} className="rounded-2xl border border-slate-200 bg-slate-50 p-4">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500">
                {col.label}
              </h3>
              <div className="mt-3 space-y-2.5">
                {tasks
                  .filter((t) => col.states.includes(t.state))
                  .map((t) => (
                    <div key={t.id} className="rounded-xl border border-slate-200 bg-white p-3 text-xs">
                      <p className="font-semibold text-slate-900">{t.title}</p>
                      <div className="mt-1.5 flex items-center justify-between">
                        <Badge variant="slate">{t.state.replace("_", " ")}</Badge>
                        {t.revision > 0 ? <span className="text-slate-400">r{t.revision}</span> : null}
                      </div>
                    </div>
                  ))}
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Submit Revision Modal */}
      {submitTarget ? (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/50 p-4">
          <div className="w-full max-w-md rounded-2xl bg-white p-6 shadow-xl">
            <h3 className="text-base font-bold text-slate-900">
              Submit Work for Review: {submitTarget.title}
            </h3>
            <textarea
              rows={4}
              value={workSummary}
              onChange={(e) => setWorkSummary(e.target.value)}
              placeholder="Summarize completed deliverables and test evidence..."
              className="mt-3 w-full rounded-xl border border-slate-200 p-3 text-sm"
            />
            <div className="mt-4 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setSubmitTarget(null)}
                className="rounded-xl border border-slate-200 px-3.5 py-2 text-xs font-medium"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={() => void handleSubmitWork()}
                className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white"
              >
                Submit Revision
              </button>
            </div>
          </div>
        </div>
      ) : null}

      {/* Mandatory Review Modal */}
      {reviewTarget ? (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/50 p-4">
          <div className="w-full max-w-md rounded-2xl bg-white p-6 shadow-xl">
            <h3 className="text-base font-bold text-slate-900">
              Review Revision {reviewTarget.revision}: {reviewTarget.title}
            </h3>
            <textarea
              rows={3}
              value={reviewReason}
              onChange={(e) => setReviewReason(e.target.value)}
              placeholder="Feedback / reason (mandatory when requesting changes)..."
              className="mt-3 w-full rounded-xl border border-slate-200 p-3 text-sm"
            />
            <div className="mt-4 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setReviewTarget(null)}
                className="rounded-xl border border-slate-200 px-3 py-2 text-xs"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={() => void handleReview("changes_requested")}
                className="rounded-xl bg-rose-600 px-3.5 py-2 text-xs font-semibold text-white"
              >
                Request Changes
              </button>
              <button
                type="button"
                onClick={() => void handleReview("approved")}
                className="rounded-xl bg-emerald-600 px-3.5 py-2 text-xs font-semibold text-white"
              >
                Approve
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
