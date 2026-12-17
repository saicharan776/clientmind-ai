"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { FormEvent, Suspense, useEffect, useState } from "react";
import { ArrowRight, CheckCircle2, KeyRound, ShieldCheck } from "lucide-react";
import { useAuthSession } from "@/hooks/useAuthSession";
import { useClientMind } from "@/hooks/useClientMindStore";

function AcceptInviteContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const auth = useAuthSession();
  const { pushToast } = useClientMind();

  const initialToken = searchParams.get("token") ?? "";
  const [token, setToken] = useState(initialToken);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [acceptedInfo, setAcceptedInfo] = useState("");

  useEffect(() => {
    if (initialToken) {
      setToken(initialToken);
    }
  }, [initialToken]);

  async function handleAccept(e: FormEvent) {
    e.preventDefault();
    setError("");
    setAcceptedInfo("");

    if (auth.isDemoMode) {
      setError("Switch out of local demo mode to accept a real workspace invitation.");
      return;
    }
    if (token.trim().length < 16) {
      setError("Enter a valid invitation token (at least 16 characters).");
      return;
    }

    setBusy(true);
    try {
      const membership = await auth.acceptInvitation(token);
      setAcceptedInfo(
        `Joined ${membership.business_name} as ${membership.role}.`
      );
      pushToast(`Joined ${membership.business_name}`, "emerald");
      router.push(membership.role === "client" ? "/portal" : "/");
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Unable to accept invitation token. Confirm your email matches the invitation."
      );
    } finally {
      setBusy(false);
    }
  }

  const nextLoginUrl = token.trim()
    ? `/login?next=${encodeURIComponent(`/accept-invite?token=${token.trim()}`)}`
    : "/login?next=%2Faccept-invite";

  return (
    <div className="mx-auto max-w-md rounded-3xl border border-slate-200 bg-white p-8 shadow-xl">
      <div className="flex items-center gap-2 text-indigo-600">
        <KeyRound className="h-5 w-5" />
        <span className="text-xs font-bold uppercase tracking-wider">
          Workspace Invitation
        </span>
      </div>
      <h1 className="mt-2 text-xl font-bold text-slate-900">Accept Invitation</h1>
      <p className="mt-1 text-xs text-slate-500">
        Join an existing business workspace as an invited employee or client portal user.
      </p>

      {error ? (
        <p
          role="alert"
          className="mt-4 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs font-medium text-rose-800"
        >
          {error}
        </p>
      ) : null}

      {acceptedInfo ? (
        <div
          role="status"
          className="mt-4 flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 p-3.5 text-xs text-emerald-900"
        >
          <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
          <span>{acceptedInfo}</span>
        </div>
      ) : null}

      {!auth.isDemoMode && auth.status !== "authenticated" ? (
        <div className="mt-5 space-y-3 rounded-2xl border border-indigo-100 bg-indigo-50/70 p-4 text-xs text-indigo-950">
          <p className="flex items-center gap-1.5 font-semibold">
            <ShieldCheck className="h-4 w-4 text-indigo-600" />
            Sign in required first
          </p>
          <p className="text-indigo-900/80">
            Your signed-in account email must match the invited email address before
            FastAPI activates your membership.
          </p>
          <Link
            href={nextLoginUrl}
            className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-indigo-600 py-2.5 text-xs font-semibold text-white hover:bg-indigo-700"
          >
            Sign in to Accept Invitation
            <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>
      ) : (
        <form onSubmit={(e) => void handleAccept(e)} className="mt-5 space-y-4">
          <label className="block text-xs font-semibold text-slate-700">
            Invitation Token
            <input
              required
              minLength={16}
              maxLength={256}
              value={token}
              onChange={(e) => setToken(e.target.value)}
              placeholder="Paste invitation token..."
              className="mt-1 w-full rounded-xl border border-slate-300 px-3.5 py-2.5 font-mono text-xs"
            />
          </label>
          <button
            type="submit"
            disabled={busy}
            className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 py-2.5 text-sm font-semibold text-white shadow-sm disabled:opacity-50"
          >
            {busy ? "Verifying invitation..." : "Accept & Join Workspace"}
            <ArrowRight className="h-4 w-4" />
          </button>
        </form>
      )}

      <p className="mt-5 text-center text-xs text-slate-500">
        <Link href="/login" className="font-semibold text-indigo-600 hover:underline">
          Back to Sign in
        </Link>
      </p>
    </div>
  );
}

export default function AcceptInvitePage() {
  return (
    <Suspense fallback={<p role="status" className="p-6 text-center text-sm">Loading invitation…</p>}>
      <AcceptInviteContent />
    </Suspense>
  );
}
