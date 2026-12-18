"use client";

import { FormEvent, useEffect, useRef, useState } from "react";
import { KeyRound } from "lucide-react";
import { publicEnv } from "@/lib/env";
import { passwordError, verifyRecovery } from "@/lib/recovery";

export default function ResetPasswordPage() {
  const pending = useRef<ReturnType<typeof verifyRecovery> | null>(null);
  const [phase, setPhase] = useState<"checking" | "invalid" | "ready" | "saving" | "done">("checking");
  const [message, setMessage] = useState("");

  useEffect(() => {
    let active = true;
    if (!pending.current) {
      const hash = window.location.hash;
      window.history.replaceState(window.history.state, "", "/reset-password");
      pending.current = verifyRecovery(publicEnv.supabaseUrl, publicEnv.supabaseAnonKey, hash);
    }
    pending.current.then(
      () => { if (active) setPhase("ready"); },
      () => { if (active) setPhase("invalid"); }
    );
    return () => { active = false; };
  }, []);

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (phase !== "ready" || !pending.current) return;
    const fields = new FormData(event.currentTarget);
    const password = String(fields.get("password") ?? "");
    const problem = passwordError(password, String(fields.get("confirmation") ?? ""));
    setMessage(problem);
    if (problem) return;
    setPhase("saving");
    try {
      const auth = await pending.current;
      const { error } = await auth.updateUser({ password });
      if (error) {
        if (error.status === 401 || error.status === 403 || error.code === "session_not_found") {
          setPhase("invalid");
          return;
        }
        setMessage(error.code === "same_password" ? "Choose a password different from your current one."
          : error.code === "weak_password" ? "Choose a stronger password with letters, numbers and symbols."
          : "We couldn’t update your password. Try again or request a new link.");
        setPhase("ready");
        return;
      }
      pending.current = null;
      setPhase("done");
      await auth.signOut({ scope: "local" }).catch(() => {});
    } catch {
      setMessage("We couldn’t reach the sign-in service. Please try again.");
      setPhase("ready");
    }
  }

  const action = "block w-full rounded-xl bg-indigo-600 px-4 py-3 text-center text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-50";
  return (
    <div className="mx-auto max-w-md rounded-3xl border border-slate-200 bg-white p-8 shadow-xl">
      <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-indigo-600">
        <KeyRound size={18} /> ClientMind AI
      </div>
      <h1 className="mt-4 text-2xl font-bold">
        {phase === "done" ? "Password updated" : phase === "invalid" ? "Reset link unavailable" : "Create a new password"}
      </h1>
      {phase === "checking" && <p role="status" className="mt-4">Checking your reset link…</p>}
      {phase === "invalid" && <p role="alert" className="mt-4 text-sm">This link is missing, expired or already used. Request a new link and open the latest email.</p>}
      {phase === "done" && <p role="status" className="mt-4 text-sm">You can now sign in with your new password.</p>}
      {(phase === "ready" || phase === "saving") && (
        <form onSubmit={save} className="mt-5 space-y-5">
          <p className="text-sm text-slate-600">Use at least 8 characters.</p>
          {["password", "confirmation"].map(name => (
            <label key={name} className="block text-sm font-semibold">
              {name === "password" ? "New password" : "Confirm new password"}
              <input name={name} type="password" required minLength={8} autoComplete="new-password"
                className="mt-2 block w-full rounded-xl border border-slate-300 px-3 py-2.5" />
            </label>
          ))}
          {message && <p role="alert" className="text-sm text-rose-700">{message}</p>}
          <button disabled={phase === "saving"} className={action}>
            {phase === "saving" ? "Updating…" : "Update password"}
          </button>
        </form>
      )}
      {phase === "invalid" && <a className={action + " mt-5"} href="/forgot-password">Request a new link</a>}
      <a className={phase === "done" ? action + " mt-5" : "mt-5 block text-center text-sm font-semibold text-indigo-600"} href="/login">Back to sign in</a>
    </div>
  );
}
