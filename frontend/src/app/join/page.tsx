"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useEffect, useRef, useState } from "react";
import { useAuthSession } from "@/hooks/useAuthSession";
import { apiFetch } from "@/lib/api/client";

type Invitation = { email: string; workspace: string; role: "employee" | "client" };
const base = "/businesses/invitations/";

export default function JoinWorkspace() {
  const auth = useAuthSession();
  const router = useRouter();
  const token = useRef("");
  const [invite, setInvite] = useState<Invitation>();
  const [existing, setExisting] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    token.current ||= window.location.hash.slice(1);
    window.history.replaceState(window.history.state, "", "/join");
    if (!/^mail\.[A-Za-z0-9_-]{43}$/.test(token.current)) {
      setError("Open the complete invitation link from your email.");
      return;
    }
    let active = true;
    apiFetch<Invitation>(base + "preview", {
      method: "POST", body: JSON.stringify({ token: token.current }),
    }).then(data => { if (active) setInvite(data); })
      .catch(e => { if (active) setError(e.message); });
    return () => { active = false; };
  }, []);

  const signedIn = auth.status === "authenticated" && !auth.isDemoMode;
  const matches = signedIn && auth.user?.email.toLowerCase() === invite?.email.toLowerCase();

  async function join(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!invite || busy || (signedIn && !matches)) return;
    const fields = new FormData(event.currentTarget);
    const password = String(fields.get("password") ?? "");
    if (!matches && !existing && password !== fields.get("confirm")) {
      setError("The passwords don’t match.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      if (!matches) {
        if (!existing) {
          await apiFetch(base + "account", {
            method: "POST",
            body: JSON.stringify({ token: token.current, full_name: fields.get("name"), password }),
          });
          setExisting(true);
        }
        await auth.login(invite.email, password);
      }
      const membership = await auth.acceptInvitation(token.current);
      router.replace(membership.role === "client" ? "/portal" : "/");
    } catch (e) {
      const message = (e as Error).message;
      if (message.includes("Account already exists")) setExisting(true);
      setError(message);
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto w-full max-w-md rounded-3xl border border-slate-200 bg-white p-8 shadow-sm">
      <p className="text-sm font-semibold text-indigo-600">ClientMind AI · Workspace invitation</p>
      <h1 className="mt-3 text-2xl font-bold text-slate-900">{invite ? "Join " + invite.workspace : "Your invitation"}</h1>
      {error && <p role="alert" className="my-4 text-sm text-red-700">{error}</p>}
      {!invite && !error && <p role="status">Checking your invitation…</p>}
      {invite && <p className="my-4 break-words text-sm">{invite.email} · {invite.role === "client" ? "Client portal" : "Employee"}</p>}
      {invite && auth.status !== "loading" && (auth.isDemoMode ?
        <button onClick={auth.exitDemoMode}>Exit demo to continue</button> :
        signedIn && !matches ?
        <button onClick={() => void auth.signOut()}>Sign out to use the invited email</button> :
        <form onSubmit={join}>
          <fieldset disabled={busy} className="grid gap-4 text-sm [&_input]:mt-1 [&_input]:w-full [&_input]:rounded-xl [&_input]:border [&_input]:border-slate-300 [&_input]:p-3">
            {!matches && <>
              <input type="hidden" autoComplete="username" value={invite.email} />
              {!existing && <label>Full name<input name="name" autoComplete="name" required minLength={2} maxLength={120} /></label>}
              <label>{existing ? "Your password" : "Create a password (8+ characters)"}
                <input key={String(existing)} name="password" type="password" required autoComplete={existing ? "current-password" : "new-password"} minLength={existing ? 1 : 8} maxLength={128} />
              </label>
              {!existing && <label>Confirm password<input name="confirm" type="password" autoComplete="new-password" required /></label>}
            </>}
            <button className="rounded-xl bg-indigo-600 p-3 font-semibold text-white" type="submit">
              {busy ? "Joining…" : matches ? "Accept and join" : existing ? "Sign in and join" : "Create password and join"}
            </button>
            {!matches && <button type="button" className="text-indigo-700" onClick={() => { setExisting(!existing); setError(""); }}>
              {existing ? "New to ClientMind? Create a password" : "Already have an account? Sign in"}
            </button>}
            {existing && !matches && <Link href="/forgot-password" target="_blank">Forgot password?</Link>}
          </fieldset>
        </form>)}
      {!invite && error && <Link href="/login">Back to sign in</Link>}
    </main>
  );
}
