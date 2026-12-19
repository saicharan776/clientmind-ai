"use client";

import { useState } from "react";
import { useAuthSession } from "@/hooks/useAuthSession";
import { createSupabaseBrowserClient } from "@/lib/supabase/client";

export function PlatformChallenge({ founder = false, accountSetup = false }: { founder?: boolean; accountSetup?: boolean }) {
  const auth = useAuthSession();
  const [error, setError] = useState("");
  const [enrollment, setEnrollment] = useState<{ id: string; qr_code: string } | null>(null);
  async function enroll() {
    const client = createSupabaseBrowserClient();
    if (!client) return;
    setBusy(true);
    try {
      const factors = await client.auth.mfa.listFactors();
      if (factors.error) throw factors.error;
      if (factors.data.totp.length > 0) {
        setError("An authenticator is already enrolled. Enter its current code.");
        return;
      }
      const result = await client.auth.mfa.enroll({factorType: "totp"});
      if (result.error) throw result.error;
      setEnrollment({id: result.data.id, qr_code: result.data.totp.qr_code});
      setError("");
    } catch {
      setError("Unable to start enrollment. Sign in again or contact support.");
    } finally { setBusy(false); }
  }
  const [busy, setBusy] = useState(false);

  async function verify(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const code = String(new FormData(event.currentTarget).get("code"));
    setBusy(true);
    setError("");
    try {
      const client = createSupabaseBrowserClient();
      if (!client) throw new Error();
      const factors = await client.auth.mfa.listFactors();
      if (factors.error) throw factors.error;
      const factor = enrollment ?? factors.data.totp.find(item => item.status === "verified");
      if (!factor) {
        setError(founder || accountSetup ? "Set up your authenticator first." : "No verified authenticator. Contact the database operator to complete CEO enrollment.");
        return;
      }
      const result = await client.auth.mfa.challengeAndVerify({ factorId: factor.id, code });
      if (result.error) throw result.error;
      const me = await auth.refreshAuthSession();
      if (!me?.mfa_verified) throw new Error();
    } catch {
      setError("Verification failed. Check your authenticator code and try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className={founder || accountSetup ? "" : "grid min-h-screen place-items-center bg-slate-50 p-6"}>
      <form onSubmit={verify} className="w-full max-w-sm space-y-4 rounded-2xl bg-white p-7 shadow">
        <h1 className="text-xl font-bold">{accountSetup ? "Secure your account" : founder ? "Verify to manage administrator access" : "Verify platform access"}</h1>
        {(founder || accountSetup) && !enrollment && <button type="button" disabled={busy} onClick={() => void enroll()}
          className="text-indigo-700">Set up an authenticator</button>}
        {enrollment && <div>Scan privately with your authenticator app.
          <img alt="Authenticator enrollment QR code" width={200} height={200} src={enrollment.qr_code} />
        </div>}
        <label className="block">Six-digit authenticator code
          <input required name="code" pattern="[0-9]{6}" inputMode="numeric" autoComplete="one-time-code"
            className="mt-2 block w-full rounded-lg border p-3 tracking-widest" />
        </label>
        {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
        <button disabled={busy} className="w-full rounded-lg bg-indigo-600 p-3 text-white">
          {busy ? "Verifying..." : "Verify"}
        </button>
        <button type="button" onClick={() => void auth.signOut()}>Sign out</button>
      </form>
    </section>
  );
}
