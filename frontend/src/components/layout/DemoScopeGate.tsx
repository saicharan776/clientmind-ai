"use client";

import Link from "next/link";
import React from "react";
import { ArrowLeft, Layers, Users } from "lucide-react";
import { useAuthSession } from "@/hooks/useAuthSession";

export function DemoScopeGate({
  featureName,
  children,
}: {
  featureName: string;
  children?: React.ReactNode;
}) {
  const auth = useAuthSession();

  if (auth.isDemoMode && children !== undefined) {
    return <>{children}</>;
  }

  return (
    <div className="mx-auto max-w-xl rounded-2xl border border-slate-200 bg-white p-8 text-center shadow-xs">
      <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-indigo-50 text-indigo-600">
        <Layers className="h-6 w-6" />
      </div>
      <h1 className="mt-4 text-xl font-bold text-slate-900">{featureName}</h1>
      <p className="mt-2 text-sm text-slate-600">
        This module is disabled in the current live demo release. Use the active dashboard
        and client management views to explore live multi-tenant authentication, workspace
        selection, and client records.
      </p>
      <div className="mt-6 flex flex-wrap justify-center gap-3">
        <Link
          href="/"
          className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to Dashboard
        </Link>
        <Link
          href="/clients"
          className="inline-flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
        >
          <Users className="h-3.5 w-3.5" />
          Browse Clients
        </Link>
      </div>
    </div>
  );
}
