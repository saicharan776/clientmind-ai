"use client";

import Link from "next/link";
import { FormEvent, useState } from "react";
import { Mail } from "lucide-react";
import { useAuthSession } from "@/hooks/useAuthSession";

export default function ForgotPasswordPage() {
  const auth = useAuthSession();
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [sentMessage, setSentMessage] = useState("");
  const [error, setError] = useState("");

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!email.trim()) return;
    setError("");
    setSentMessage("");

    if (auth.isDemoMode) {
      setSentMessage(
        `Demo preview: password recovery instructions simulated for ${email.trim()}.`
      );
      return;
    }

    setBusy(true);
    try {
      const redirectTo =
        typeof window !== "undefined" ? `${window.location.origin}/login` : undefined;
      const msg = await auth.requestPasswordRecovery(email, redirectTo);
      setSentMessage(msg);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Unable to initiate password recovery."
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-md rounded-3xl border border-slate-200 bg-white p-8 shadow-xl">
      <div className="flex items-center gap-2 text-indigo-600">
        <Mail className="h-5 w-5" />
        <span className="text-xs font-bold uppercase tracking-wider">Account Recovery</span>
      </div>
      <h1 className="mt-2 text-xl font-bold text-slate-900">Reset Password</h1>
      <p className="mt-1 text-xs text-slate-500">
        Enter your account email to receive Supabase Auth recovery instructions.
      </p>

      {error ? (
        <p
          role="alert"
          className="mt-4 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs font-medium text-rose-800"
        >
          {error}
        </p>
      ) : null}

      {sentMessage ? (
        <div
          role="status"
          className="mt-5 rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-xs text-emerald-800"
        >
          {sentMessage}
        </div>
      ) : null}

      <form onSubmit={(e) => void handleSubmit(e)} className="mt-5 space-y-4">
        <label className="block text-xs font-semibold text-slate-700">
          Work Email
          <input
            type="email"
            required
            autoComplete="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="alex@agency.com"
            className="mt-1 w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm"
          />
        </label>
        <button
          type="submit"
          disabled={busy}
          className="w-full rounded-xl bg-indigo-600 py-2.5 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
        >
          {busy ? "Sending..." : "Send Recovery Link"}
        </button>
      </form>

      <p className="mt-5 text-center text-xs text-slate-500">
        <Link href="/login" className="font-semibold text-indigo-600 hover:underline">
          Back to Sign in
        </Link>
      </p>
    </div>
  );
}
