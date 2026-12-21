"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { FormEvent, Suspense, useState } from "react";
import { ArrowRight, Brain, ShieldCheck, Sparkles } from "lucide-react";
import { isSafeInternalPath, useAuthSession } from "@/hooks/useAuthSession";
import { useClientMind } from "@/hooks/useClientMindStore";

function LoginFormContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const auth = useAuthSession();
  const { team, switchActiveUser, pushToast } = useClientMind();

  const [email, setEmail] = useState(
    auth.isDemoMode ? "alex@pixelcraft.studio" : ""
  );
  const [show, setShow] = useState(false);
  const [password, setPassword] = useState(
    auth.isDemoMode ? "demo-password" : ""
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const nextPath = isSafeInternalPath(searchParams.get("next"));
  const approvals = !auth.isDemoMode && searchParams.get("mode") === "approvals";

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError("");

    if (auth.isDemoMode) {
      const matched = team.find(
        (m) => m.email.toLowerCase() === email.trim().toLowerCase()
      );
      if (!matched || matched.status !== "active") {
        setError("Choose an active demo profile below or enter its email.");
        return;
      }
      switchActiveUser(matched.id);
      pushToast(`Signed in to preview workspace as ${matched.name}`, "emerald");
      router.push(matched.role === "client" ? "/portal" : "/");
      return;
    }

    setBusy(true);
    try {
      const session = await auth.login(email, password);
      if (approvals) {
        if (!session.me?.is_platform_ceo) {
          await auth.signOut();
          setError("Company approvals require the platform administrator account. Use workspace sign-in for other accounts.");
          return;
        }
        router.replace("/platform/applications");
        return;
      }
      pushToast(`Signed in as ${session.user.full_name}`, "emerald");
      const returningToActivation = /^\/(activate|applications)\/?(?:[?#]|$)/.test(nextPath);
      if (returningToActivation && session.me?.active_workspace &&
          !session.me.has_activation_pending && !session.me.has_pending_application) {
        router.replace(session.me.active_workspace.role === "client" ? "/portal" : "/");
      } else if (nextPath !== "/") {
        router.push(nextPath);
      } else if (session.me?.recommended_destination) {
        router.push(session.me.recommended_destination);
      } else if (session.workspace?.role === "client") {
        router.push("/portal");
      } else {
        router.push("/");
      }
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Unable to sign in with these credentials."
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto grid max-w-4xl overflow-hidden rounded-3xl border border-slate-200 bg-white shadow-xl lg:grid-cols-2">
      <div className="flex flex-col justify-between bg-gradient-to-br from-slate-900 via-indigo-950 to-violet-950 p-8 text-white">
        <div>
          <span className="inline-flex items-center gap-1.5 rounded-full bg-white/10 px-3 py-1 text-xs font-semibold text-teal-300">
            <Brain className="h-3.5 w-3.5" />
            ClientMind AI
          </span>
          <h1 className="mt-4 text-2xl font-bold tracking-tight">
            Enterprise client delivery &amp; long-term relationship memory.
          </h1>
          <p className="mt-3 text-sm text-indigo-100/80">
            Track client conversations, milestones, approvals, and deliverables in one secure,
            role-isolated workspace.
          </p>
        </div>

        <div className="mt-8 space-y-2.5 rounded-2xl bg-white/10 p-4 text-xs text-indigo-100">
          <p className="flex items-center gap-2 font-semibold text-white">
            <ShieldCheck className="h-4 w-4 text-emerald-300" />
            {auth.isDemoMode ? "Explicit Demo Mode Active" : "Role-Scoped Workspace Security"}
          </p>
          <p>
            {auth.isDemoMode
              ? "Running against isolated browser demo fixtures. Exit demo mode to sign in to your live workspace."
              : "Workspaces, projects, and client portals enforce strict company boundaries and approval controls."}
          </p>
        </div>
      </div>

      <div className="p-8">
        <h2 className="text-xl font-bold text-slate-900">{approvals ? "Company approvals" : "Sign in to ClientMind AI"}</h2>
        <p className="mt-1 text-xs text-slate-500">
          {auth.isDemoMode
            ? "Enter a demo persona email or pick a quick-launch profile."
            : approvals ? "Platform administrator only. Verify with your authenticator to review workspace requests."
            : searchParams.get("confirmed") === "1"
              ? "Sign in with your registration email and password to check your application status."
              : "Sign in with your verified workspace email and password."}
        </p>

        {error ? (
          <p
            role="alert"
            className="mt-4 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs font-medium text-rose-800"
          >
            {error}
          </p>
        ) : null}

        <form onSubmit={(e) => void handleSubmit(e)} className="mt-6 space-y-4">
          <div>
            <label htmlFor="login-email" className="block text-xs font-semibold text-slate-700">
              Work Email
            </label>
            <input
              id="login-email"
              type="email"
              required
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="alex@agency.com"
              className="mt-1 w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm focus:border-indigo-500 focus:outline-none"
            />
          </div>
          <div>
            <div className="flex items-center justify-between">
              <label htmlFor="login-password" className="block text-xs font-semibold text-slate-700">
                Password
              </label>
              <button
                type="button"
                className="text-xs font-medium text-indigo-700 hover:underline"
                onClick={() => setShow(!show)}
              >
                {show ? "Hide" : "Show"} password
              </button>
            </div>
            <input
              id="login-password"
              type={show ? "text" : "password"}
              required
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="mt-1 w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm focus:border-indigo-500 focus:outline-none"
            />
          </div>

          <button
            type="submit"
            disabled={busy}
            className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 py-2.5 text-sm font-semibold text-white shadow-sm hover:opacity-95 disabled:opacity-50"
          >
            {busy ? "Signing in..." : approvals ? "Review company requests" : "Enter Workspace"}
            <ArrowRight className="h-4 w-4" />
          </button>
        </form>

        {auth.isDemoMode ? (
          <div className="mt-5 space-y-2 border-t border-slate-100 pt-5">
            <p className="text-[11px] font-semibold uppercase text-slate-400">
              Quick Persona Launch (Demo Only)
            </p>
            <div className="flex flex-wrap gap-2">
              {team
                .filter((m) => m.status === "active")
                .map((m) => (
                  <button
                    key={m.id}
                    type="button"
                    onClick={() => {
                      switchActiveUser(m.id);
                      router.push(m.role === "client" ? "/portal" : "/");
                    }}
                    className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-3 py-1 text-[11px] font-semibold text-slate-700 hover:bg-indigo-50 hover:text-indigo-700"
                  >
                    <Sparkles className="h-3 w-3 text-indigo-500" />
                    {m.name.split(" ")[0]} ({m.role})
                  </button>
                ))}
            </div>
          </div>
        ) : auth.canToggleDemo ? (
          <div className="mt-4 border-t border-slate-100 pt-4 text-center">
            <button
              type="button"
              onClick={() => {
                auth.enterDemoMode();
                router.push("/");
              }}
              className="text-xs font-medium text-slate-500 hover:text-indigo-600 hover:underline"
            >
              Launch explicit local dev demo (no live backend)
            </button>
          </div>
        ) : null}

        {!auth.isDemoMode && (
          <Link href={approvals ? "/login" : "/login?mode=approvals"}
            className="mt-5 flex items-center gap-2 text-sm font-semibold text-indigo-700 hover:underline">
            <ShieldCheck className="h-4 w-4" aria-hidden />
            {approvals ? "Back to workspace sign-in" : "Platform administrator sign-in"}
          </Link>
        )}
        <div className="mt-6 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
          <Link href="/forgot-password" className="hover:text-indigo-600 hover:underline">
            Forgot password?
          </Link>
          <div className="flex flex-wrap items-center gap-3">
            <Link href="/accept-invite" className="hover:text-indigo-600 hover:underline">
              Accept invite
            </Link>
            <Link href="/register-member" className="hover:text-indigo-600 hover:underline">
              Join company
            </Link>
            <Link href="/register" className="font-semibold text-indigo-600 hover:underline">
              Register company
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
}

export default function LoginPage() {
  return (
    <Suspense fallback={<p role="status" className="p-6 text-center text-sm">Loading sign in…</p>}>
      <LoginFormContent />
    </Suspense>
  );
}
