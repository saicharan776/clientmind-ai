"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { CheckCircle2, KeyRound, ShieldAlert } from "lucide-react";
import { useAuthSession } from "@/hooks/useAuthSession";

export default function ActivateCompanyPage() {
  const auth = useAuthSession();
  const router = useRouter();
  const tokenRef = useRef("");
  const [phase, setPhase] = useState<"idle" | "submitting" | "done" | "error">("idle");
  const [message, setMessage] = useState("");

  useEffect(() => {
    if (!tokenRef.current) {
      const hashToken = window.location.hash.slice(1).trim();
      if (hashToken) {
        tokenRef.current = hashToken;
        window.history.replaceState(window.history.state, "", "/activate");
      }
    }
    if (!tokenRef.current) {
      setPhase("error");
      setMessage("Open the complete activation link provided for your approved company.");
    }
  }, []);

  async function handleActivate() {
    if (!tokenRef.current || phase === "submitting") return;
    setPhase("submitting");
    setMessage("");
    try {
      await auth.acceptActivation(tokenRef.current);
      setPhase("done");
      setTimeout(() => router.replace("/"), 600);
    } catch (err) {
      setPhase("error");
      setMessage(
        err instanceof Error ? err.message : "This activation link is invalid or expired."
      );
    }
  }

  return (
    <main className="mx-auto max-w-md rounded-3xl border border-slate-200 bg-white p-8 text-center shadow-lg">
      <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-indigo-50 text-indigo-600">
        <KeyRound className="h-6 w-6" />
      </div>
      <h1 className="mt-4 text-xl font-bold text-slate-900">Company Workspace Activation</h1>

      {auth.status === "loading" ? (
        <p role="status" className="mt-4 text-xs text-slate-500">Checking session...</p>
      ) : auth.status !== "authenticated" ? (
        <div className="mt-4 space-y-4">
          <p className="text-xs text-slate-600">
            Sign in with the founder account that submitted the approved company application, then activate.
          </p>
          <Link
            href={`/login?next=${encodeURIComponent("/applications")}`}
            className="inline-block w-full rounded-xl bg-indigo-600 px-4 py-2.5 text-xs font-semibold text-white"
          >
            Sign in as Founder
          </Link>
        </div>
      ) : phase === "done" ? (
        <div role="status" className="mt-4 space-y-2 text-emerald-700">
          <CheckCircle2 className="mx-auto h-8 w-8 text-emerald-600" />
          <p className="text-sm font-semibold">Workspace activated! Redirecting...</p>
        </div>
      ) : phase === "error" ? (
        <div role="alert" className="mt-4 space-y-4">
          <ShieldAlert className="mx-auto h-8 w-8 text-rose-500" />
          <p className="text-xs text-rose-700">{message}</p>
          <Link href="/applications" className="inline-block text-xs font-semibold text-indigo-600 hover:underline">
            View Company Applications
          </Link>
        </div>
      ) : (
        <div className="mt-5 space-y-4">
          <p className="text-xs text-slate-600">
            Signed in as <strong>{auth.user?.email}</strong>. Click below to finalize workspace activation.
          </p>
          <button
            type="button"
            disabled={phase === "submitting"}
            onClick={() => void handleActivate()}
            className="w-full rounded-xl bg-indigo-600 px-4 py-2.5 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
          >
            {phase === "submitting" ? "Activating..." : "Activate Company Workspace"}
          </button>
        </div>
      )}
    </main>
  );
}
