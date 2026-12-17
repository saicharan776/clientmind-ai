"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useState } from "react";
import { ArrowRight, Building2, CheckCircle2 } from "lucide-react";
import { useAuthSession } from "@/hooks/useAuthSession";
import { useClientMind } from "@/hooks/useClientMindStore";

export default function RegisterPage() {
  const router = useRouter();
  const auth = useAuthSession();
  const { activeRole, updateWorkspace, pushToast } = useClientMind();

  const [fullName, setFullName] = useState("");
  const [businessName, setBusinessName] = useState("");
  const [industry, setIndustry] = useState("");
  const [email, setEmail] = useState("");
  const [show, setShow] = useState(false);
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [confirmEmailNote, setConfirmEmailNote] = useState("");

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError("");
    setConfirmEmailNote("");

    if (auth.isDemoMode) {
      if (activeRole !== "owner" || !businessName.trim() || !fullName.trim()) {
        pushToast("Use the owner demo profile and enter your name and workspace.", "amber");
        return;
      }
      updateWorkspace({
        name: businessName.trim(),
        industry: industry.trim() || "Digital Agency",
      });
      pushToast(
        `Updated local demo workspace "${businessName}" for ${fullName}`,
        "emerald"
      );
      router.push("/");
      return;
    }

    setBusy(true);
    try {
      const res = await auth.register({
        full_name: fullName.trim(),
        business_name: businessName.trim(),
        industry: industry.trim() || null,
        email: email.trim(),
        password,
      });
      if (res.requires_email_confirmation || !res.access_token) {
        setConfirmEmailNote(
          `Workspace "${res.workspace?.business_name ?? businessName}" created. Check ${res.user.email} to confirm your email before signing in.`
        );
        return;
      }
      pushToast(
        `Created workspace "${res.workspace?.business_name ?? businessName}"`,
        "emerald"
      );
      router.push("/");
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Unable to create workspace with these details."
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-md rounded-3xl border border-slate-200 bg-white p-8 shadow-xl">
      <div className="flex items-center gap-2 text-indigo-600">
        <Building2 className="h-5 w-5" />
        <span className="text-xs font-bold uppercase tracking-wider">
          New Tenant Workspace
        </span>
      </div>
      <h1 className="mt-2 text-xl font-bold text-slate-900">Create Business Workspace</h1>
      <p className="mt-1 text-xs text-slate-500">
        Create a private workspace for your business and manage its clients as the owner.
      </p>

      {error ? (
        <p
          role="alert"
          className="mt-4 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs font-medium text-rose-800"
        >
          {error}
        </p>
      ) : null}

      {confirmEmailNote ? (
        <div
          role="status"
          className="mt-4 flex items-start gap-2 rounded-xl border border-emerald-200 bg-emerald-50 p-3.5 text-xs text-emerald-900"
        >
          <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
          <div>
            <p>{confirmEmailNote}</p>
            <Link
              href="/login"
              className="mt-2 inline-block font-semibold text-emerald-800 underline"
            >
              Proceed to Sign in
            </Link>
          </div>
        </div>
      ) : null}

      <form onSubmit={(e) => void handleSubmit(e)} className="mt-6 space-y-4">
        <label className="block text-xs font-semibold text-slate-700">
          Full Name
          <input
            required
            minLength={2}
            maxLength={120}
            autoComplete="name"
            value={fullName}
            onChange={(e) => setFullName(e.target.value)}
            placeholder="Alex Rivera"
            className="mt-1 w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm"
          />
        </label>
        <label className="block text-xs font-semibold text-slate-700">
          Business Name
          <input
            required
            minLength={2}
            maxLength={120}
            value={businessName}
            onChange={(e) => setBusinessName(e.target.value)}
            placeholder="PixelCraft Digital Studio"
            className="mt-1 w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm"
          />
        </label>
        <label className="block text-xs font-semibold text-slate-700">
          Industry (optional)
          <input
            maxLength={100}
            value={industry}
            onChange={(e) => setIndustry(e.target.value)}
            placeholder="Digital & AI Agency"
            className="mt-1 w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm"
          />
        </label>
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
        <div>
          <div className="flex items-center justify-between">
            <label htmlFor="register-password" className="block text-xs font-semibold text-slate-700">
              Password (minimum 8 characters)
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
            id="register-password"
            type={show ? "text" : "password"}
            minLength={8}
            maxLength={128}
            required
            autoComplete="new-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            className="mt-1 w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm"
          />
        </div>

        <button
          type="submit"
          disabled={busy}
          className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 py-2.5 text-sm font-semibold text-white shadow-sm disabled:opacity-50"
        >
          {busy ? "Provisioning workspace..." : "Create Workspace"}
          <ArrowRight className="h-4 w-4" />
        </button>
      </form>

      <p className="mt-5 text-center text-xs text-slate-500">
        Already have a workspace?{" "}
        <Link href="/login" className="font-semibold text-indigo-600 hover:underline">
          Sign in
        </Link>
      </p>
    </div>
  );
}
