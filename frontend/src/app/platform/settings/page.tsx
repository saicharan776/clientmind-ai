"use client";

import React, { useCallback, useEffect, useState } from "react";
import { ShieldCheck } from "lucide-react";
import { PlatformGuard } from "@/components/platform/PlatformShell";
import { Badge } from "@/components/ui/Badge";
import { getPlatformSettings } from "@/lib/api/platform";
import { formatUtcDateTime } from "@/lib/format";
import type { PlatformSettingsResponse } from "@/types/api";

export default function PlatformSettingsPage() {
  const [settings, setSettings] = useState<PlatformSettingsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setSettings(await getPlatformSettings());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load CEO security settings.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <PlatformGuard
      title="Platform CEO Security & Recovery"
      subtitle="Singleton principal binding, MFA readiness, session timeout, and break-glass recovery policy."
      loading={loading}
      error={error}
      onRetry={() => void load()}
    >
      {settings ? (
        <div className="grid gap-6 lg:grid-cols-2">
          <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
            <h2 className="flex items-center gap-2 text-sm font-bold text-slate-900">
              <ShieldCheck className="h-4 w-4 text-indigo-600" />
              Singleton Binding Status
            </h2>
            <dl className="mt-4 space-y-2.5 text-xs">
              <div className="flex items-center justify-between rounded-xl bg-slate-50 px-3 py-2">
                <dt className="text-slate-600">Bound Email</dt>
                <dd className="font-semibold text-slate-900">{settings.ceo_email}</dd>
              </div>
              <div className="flex items-center justify-between rounded-xl bg-slate-50 px-3 py-2">
                <dt className="text-slate-600">Bound At</dt>
                <dd className="font-medium text-slate-900">
                  {settings.bound_at ? formatUtcDateTime(settings.bound_at) : "Verified"}
                </dd>
              </div>
              <div className="flex items-center justify-between rounded-xl bg-slate-50 px-3 py-2">
                <dt className="text-slate-600">Session Assurance</dt>
                <Badge variant={settings.mfa_verified ? "emerald" : "amber"}>
                  {settings.aal.toUpperCase()} ({settings.mfa_verified ? "MFA Ready" : "No TOTP Claim"})
                </Badge>
              </div>
              <div className="flex items-center justify-between rounded-xl bg-slate-50 px-3 py-2">
                <dt className="text-slate-600">AAL2 Required by Backend Config</dt>
                <Badge variant={settings.mfa_enforced_by_config ? "emerald" : "amber"}>
                  {settings.mfa_enforced_by_config ? "Enforced" : "Optional"}
                </Badge>
              </div>
              <div className="flex items-center justify-between rounded-xl bg-slate-50 px-3 py-2">
                <dt className="text-slate-600">Max Admin Session Age</dt>
                <dd className="font-mono font-semibold text-slate-900">{settings.session_max_age_seconds}s</dd>
              </div>
            </dl>
          </div>

          <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
            <h2 className="text-sm font-bold text-slate-900">Recovery & Provisioning Architecture</h2>
            <p className="mt-2 rounded-xl bg-slate-50 px-3 py-2 font-mono text-[11px] text-slate-700">
              CLI: {settings.out_of_band_cli_path}
            </p>
            <ul className="mt-4 list-disc space-y-2 pl-5 text-xs text-slate-600">
              {settings.recovery_notes.map((note) => (
                <li key={note}>{note}</li>
              ))}
            </ul>
          </div>
        </div>
      ) : null}
    </PlatformGuard>
  );
}
