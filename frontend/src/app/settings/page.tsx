"use client";

import React, { FormEvent, useState } from "react";
import { Brain, RotateCcw, Save, ShieldCheck } from "lucide-react";
import { DemoScopeGate } from "@/components/layout/DemoScopeGate";
import { useClientMind } from "@/hooks/useClientMindStore";
import { Badge } from "@/components/ui/Badge";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";

export default function SettingsPage() {
  return (
    <DemoScopeGate featureName="Workspace Settings">
      <DemoSettingsContent />
    </DemoScopeGate>
  );
}

function DemoSettingsContent() {
  const { workspace, activeUser, activeRole, updateWorkspace, resetDemoData } =
    useClientMind();

  const [name, setName] = useState(workspace.name);
  const [industry, setIndustry] = useState(workspace.industry);
  const [retentionDays, setRetentionDays] = useState(workspace.retentionDays);
  const [confirmResetOpen, setConfirmResetOpen] = useState(false);

  function handleSave(e: FormEvent) {
    e.preventDefault();
    updateWorkspace({ name, industry, retentionDays });
  }

  return (
    <div className="animate-fade-in space-y-6">
      <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Workspace Settings
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Manage tenant configuration, Hindsight memory bank details, and data retention.
          </p>
        </div>
        <button
          type="button"
          disabled={activeRole !== "owner"}
          onClick={() => setConfirmResetOpen(true)}
          className="inline-flex items-center gap-2 rounded-xl border border-rose-200 bg-rose-50 px-4 py-2 text-xs font-semibold text-rose-700 hover:bg-rose-100 disabled:cursor-not-allowed disabled:opacity-45"
        >
          <RotateCcw className="h-3.5 w-3.5" />
          Reset Demo Data
        </button>
      </header>

      <div className="grid gap-6 lg:grid-cols-3">
        <form
          onSubmit={handleSave}
          className="space-y-4 rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xs lg:col-span-2"
        >
          <h2 className="text-base font-semibold text-slate-900">Business Profile</h2>
          <div className="grid gap-4 sm:grid-cols-2">
            <label className="text-xs font-semibold text-slate-700">
              Business Name
              <input
                value={name}
                disabled={activeRole !== "owner"}
                onChange={(e) => setName(e.target.value)}
                className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm disabled:bg-slate-50"
              />
            </label>
            <label className="text-xs font-semibold text-slate-700">
              Industry
              <input
                value={industry}
                disabled={activeRole !== "owner"}
                onChange={(e) => setIndustry(e.target.value)}
                className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm disabled:bg-slate-50"
              />
            </label>
          </div>

          <div>
            <label className="flex items-center justify-between text-xs font-semibold text-slate-700">
              <span>Memory &amp; Client Retention Window</span>
              <span className="font-mono text-indigo-600">{retentionDays} days</span>
            </label>
            <input
              type="range"
              min={30}
              max={730}
              step={15}
              disabled={activeRole !== "owner"}
              value={retentionDays}
              onChange={(e) => setRetentionDays(Number(e.target.value))}
              className="mt-2 w-full accent-indigo-600"
            />
          </div>

          {activeRole === "owner" ? (
            <button
              type="submit"
              className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2.5 text-xs font-semibold text-white hover:bg-indigo-700"
            >
              <Save className="h-3.5 w-3.5" />
              Save Workspace Settings
            </button>
          ) : (
            <p className="text-xs text-amber-700">
              Switch to Business Owner role in the top bar to modify workspace settings.
            </p>
          )}
        </form>

        <div className="space-y-4 rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xs">
          <div className="flex items-center justify-between">
            <h2 className="flex items-center gap-2 text-base font-semibold text-slate-900">
              <Brain className="h-4 w-4 text-teal-600" />
              Isolation &amp; Security
            </h2>
            <Badge variant="emerald">Active</Badge>
          </div>

          <div className="space-y-3 text-xs">
            <div className="rounded-xl bg-slate-50 p-3">
              <p className="text-[10px] font-semibold uppercase text-slate-400">
                Hindsight Memory Bank ID
              </p>
              <p className="mt-1 break-all font-mono font-medium text-slate-900">
                {workspace.hindsightBankId}
              </p>
            </div>
            <div className="rounded-xl bg-slate-50 p-3">
              <p className="text-[10px] font-semibold uppercase text-slate-400">
                Active Persona
              </p>
              <p className="mt-1 font-semibold text-slate-900">
                {activeUser.name} ({activeUser.role.toUpperCase()})
              </p>
              <p className="text-slate-500">{activeUser.email}</p>
            </div>
            <div className="flex items-start gap-2 rounded-xl border border-indigo-100 bg-indigo-50/50 p-3 text-indigo-900">
              <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-indigo-600" />
              <p>
                Frontend UI is currently running on the centralized mock service layer while
                live Supabase/Hindsight/Groq connections are paused.
              </p>
            </div>
          </div>
        </div>
      </div>

      <ConfirmDialog
        open={confirmResetOpen}
        onClose={() => setConfirmResetOpen(false)}
        onConfirm={() => {
          resetDemoData();
          setName("PixelCraft Digital Studio");
          setIndustry("Digital & AI Product Agency");
          setRetentionDays(365);
        }}
        title="Reset Demo Workspace Data?"
        description="This clears local browser changes (clients, interactions, memories, and commitments) and restores the initial demonstration dataset."
        confirmLabel="Reset Workspace"
        tone="danger"
      />
    </div>
  );
}
