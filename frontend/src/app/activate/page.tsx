"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useEffect, useRef, useState } from "react";
import { CheckCircle2, KeyRound, ShieldAlert } from "lucide-react";
import { useAuthSession } from "@/hooks/useAuthSession";

export default function ActivateCompanyPage() {
  const auth = useAuthSession();
  const router = useRouter();
  const tokenRef = useRef("");
  const [phase, setPhase] = useState<"idle" | "submitting" | "done" | "error">("idle");
  const [message, setMessage] = useState("");
  const [signingIn, setSigningIn] = useState(false);
  const [loginError, setLoginError] = useState("");

  async function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (signingIn) return;
    const fields = new FormData(event.currentTarget);
    setSigningIn(true);
    setLoginError("");
    try {
      await auth.login(String(fields.get("email")), String(fields.get("password")));
    } catch {
      setLoginError("Sign-in failed. Check your founder email and password and try again.");
    } finally {
      setSigningIn(false);
    }
  }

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

  // Old bookmarks and consumed email links can be reopened after logout.
  // Wait for /auth/me before deciding, including for multi-company founders.
  const alreadyActive = auth.status === "authenticated" && !signingIn &&
    auth.activeWorkspace && !auth.hasActivationPending &&
    (phase === "idle" || phase === "error");
  useEffect(() => {
    if (alreadyActive) router.replace(auth.activeWorkspace?.role === "client" ? "/portal" : "/");
  }, [alreadyActive, auth.activeWorkspace?.role, router]);

  async function handleActivate() {
    if (!tokenRef.current || phase === "submitting") return;
    setPhase("submitting");
    setMessage("");
    try {
      await auth.acceptActivation(tokenRef.current);
      tokenRef.current = "";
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

      {auth.status === "loading" || signingIn || alreadyActive ? (
        <p role="status" className="mt-4 text-xs text-slate-500">Checking session...</p>
      ) : auth.status !== "authenticated" ? (
        <div className="mt-4 space-y-4">
          <p className="text-xs text-slate-600">
            Sign in with the founder account that submitted the approved company application, then activate.
          </p>
          {phase === "error" ? <p role="alert">{message}</p> : (
            <form onSubmit={signIn} className="space-y-4 text-left text-sm">
              <label className="block">Founder email
                <input className="mt-1 w-full rounded-xl border p-3" name="email" type="email" autoComplete="username" required />
              </label>
              <label className="block">Password
                <input className="mt-1 w-full rounded-xl border p-3" name="password" type="password" autoComplete="current-password" required />
              </label>
              {loginError && <p role="alert" className="text-rose-700">{loginError}</p>}
              <button disabled={signingIn} className="w-full rounded-xl bg-indigo-600 p-3 font-semibold text-white disabled:opacity-50">
                {signingIn ? "Signing in..." : "Sign in as Founder"}
              </button>
            </form>
          )}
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
