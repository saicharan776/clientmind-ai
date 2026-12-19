"use client";

import Link from "next/link";
import React from "react";
import { RefreshCw, ShieldAlert, ShieldCheck } from "lucide-react";
import { useAuthSession } from "@/hooks/useAuthSession";
import { Badge } from "@/components/ui/Badge";

export function PlatformGuard({
  title,
  subtitle,
  loading,
  error,
  onRetry,
  actions,
  children,
}: {
  title: string;
  subtitle: string;
  loading?: boolean;
  error?: string | null;
  onRetry?: () => void;
  actions?: React.ReactNode;
  children: React.ReactNode;
}) {
  const auth = useAuthSession();

  if (auth.isDemoMode || !auth.isPlatformCeo) {
    return (
      <div
        role="alert"
        className="mx-auto max-w-xl rounded-2xl border border-rose-200 bg-white p-8 text-center shadow-xs"
      >
        <ShieldAlert className="mx-auto h-10 w-10 text-rose-500" />
        <h1 className="mt-3 text-xl font-bold text-slate-900">Platform CEO Access Required</h1>
        <p className="mt-2 text-sm text-slate-600">
          Platform oversight routes are restricted strictly to the verified singleton ClientMind
          CEO principal. Tenant workspaces and demo previews cannot elevate to platform access.
        </p>
        <div className="mt-5 flex justify-center gap-3">
          <Link
            href="/"
            className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
          >
            Return to Workspace
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className="animate-fade-in space-y-6">
      <header className="flex flex-col justify-between gap-4 rounded-2xl bg-gradient-to-br from-slate-900 via-indigo-950 to-slate-900 p-6 text-white shadow-md sm:flex-row sm:items-center">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <Badge variant={auth.mfaVerified ? "emerald" : "amber"}>
              <ShieldCheck className="h-3 w-3" />
              {auth.mfaVerified ? `MFA Verified (${auth.aal.toUpperCase()})` : `Session ${auth.aal.toUpperCase()}`}
            </Badge>
            <Badge variant="indigo">Singleton CEO Portal</Badge>
          </div>
          <h1 className="mt-2.5 text-2xl font-bold tracking-tight">{title}</h1>
          <p className="mt-1 text-xs text-slate-300">{subtitle}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {actions}
          {onRetry ? (
            <button
              type="button"
              onClick={onRetry}
              className="inline-flex items-center gap-1.5 rounded-xl bg-white/10 px-3.5 py-2 text-xs font-semibold text-white ring-1 ring-white/20 hover:bg-white/20"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </button>
          ) : null}
        </div>
      </header>

      {loading ? (
        <div role="status" className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {[0, 1, 2, 3].map((i) => (
              <div key={i} className="h-24 animate-pulse rounded-2xl bg-white shadow-xs" />
            ))}
          </div>
          <p className="text-center text-xs text-slate-500">Loading platform records...</p>
        </div>
      ) : error ? (
        <div
          role="alert"
          className="rounded-2xl border border-rose-200 bg-white p-8 text-center shadow-xs"
        >
          <ShieldAlert className="mx-auto h-8 w-8 text-rose-500" />
          <h2 className="mt-3 text-base font-bold text-slate-900">Unable to Load Platform Data</h2>
          <p className="mt-1 text-xs text-slate-600">{error}</p>
          {onRetry ? (
            <button
              type="button"
              onClick={onRetry}
              className="mt-4 inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Retry
            </button>
          ) : null}
        </div>
      ) : (
        children
      )}
    </div>
  );
}
