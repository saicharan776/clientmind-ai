"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useState } from "react";
import { ArrowRight, Building2, CheckCircle2 } from "lucide-react";
import { useAuthSession } from "@/hooks/useAuthSession";
import { submitCompanyApplication } from "@/lib/api/applications";
import { ApiError } from "@/lib/api/client";
import { useClientMind } from "@/hooks/useClientMindStore";

export default function RegisterPage() {
  const router = useRouter();
  const auth = useAuthSession();
  const { activeRole, updateWorkspace, pushToast } = useClientMind();

  const [fullName, setFullName] = useState("");
  const [businessName, setBusinessName] = useState("");
  const [industry, setIndustry] = useState("");
  const [email, setEmail] = useState("");
  const [contactEmail, setContactEmail] = useState("");
  const [contactPhone, setContactPhone] = useState("");
  const [description, setDescription] = useState("");
  const [show, setShow] = useState(false);
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [confirmEmailNote, setConfirmEmailNote] = useState("");
  const [returning, setReturning] = useState(false);
  const signedIn = !auth.isDemoMode && auth.status === "authenticated" && !!auth.user;
  const existing = returning || signedIn;

  function changeMode(value: boolean) {
    setReturning(value);
    setPassword("");
    setConfirmPassword("");
    setShow(false);
    setError("");
  }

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
      pushToast(`Updated local demo workspace "${businessName}" for ${fullName}`, "emerald");
      router.push("/");
      return;
    }

    if (businessName.trim().length < 2 || (!existing && fullName.trim().length < 2)) {
      setError("Use at least two characters for each name.");
      return;
    }
    if (!existing && password !== confirmPassword) {
      setError("Password and confirm password do not match.");
      return;
    }

    setBusy(true);
    try {
      if (existing) {
        const applicant = signedIn ? auth.user! : (await auth.login(email, password)).user;
        setPassword("");
        await submitCompanyApplication({
          company_name: businessName.trim(),
          industry: industry.trim() || null,
          contact_email: contactEmail.trim() || applicant.email,
          contact_phone: contactPhone.trim() || null,
          description: description.trim() || null,
        });
        pushToast("Application submitted for review", "emerald");
        router.push("/applications");
        return;
      }
      const res = await auth.register({
        full_name: fullName.trim(),
        business_name: businessName.trim(),
        industry: industry.trim() || null,
        email: email.trim(),
        password,
        contact_email: contactEmail.trim() || email.trim(),
        contact_phone: contactPhone.trim() || null,
        description: description.trim() || null,
      });
      if (res.requires_email_confirmation || !res.access_token) {
        setConfirmEmailNote(
          `Company application submitted for "${businessName.trim()}". Confirm ${res.user.email} via your inbox link, then sign in to track CEO review and activation.`
        );
        return;
      }
      pushToast(`Application submitted for "${businessName.trim()}"`, "emerald");
      router.push("/applications");
    } catch (err) {
      if (err instanceof ApiError && err.status === 0) {
        setError("We couldn’t confirm submission. Check your connection and your email or application history before trying again.");
        return;
      }
      if (!existing && err instanceof ApiError && err.status === 409) {
        changeMode(true);
      }
      setError(
        err instanceof Error
          ? err.message
          : "Unable to submit company application with these details."
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-lg rounded-3xl border border-slate-200 bg-white p-8 shadow-xl">
      <div className="flex items-center gap-2 text-indigo-600">
        <Building2 className="h-5 w-5" />
        <span className="text-xs font-bold uppercase tracking-wider">
          Company Application
        </span>
      </div>
      <h1 className="mt-2 text-xl font-bold text-slate-900">Apply for a Company Workspace</h1>
      <p className="mt-1 text-xs text-slate-500">
        New companies undergo email verification, Platform CEO review, and founder activation
        before provisioning an isolated workspace.
      </p>

      {!auth.isDemoMode && !confirmEmailNote && (signedIn ? (
        <p className="mt-4 text-sm">Applying as <strong>{auth.user?.email}</strong>. <Link className="text-indigo-700 underline" href="/applications">View applications</Link></p>
      ) : (
        <div className="mt-4 flex gap-2 rounded-xl bg-slate-100 p-1 text-sm">
          {["New account", "Existing account"].map((label, i) => (
            <button type="button" key={label} disabled={busy} aria-pressed={returning === Boolean(i)}
              className="flex-1 rounded-lg px-2 py-2 font-semibold aria-pressed:bg-white aria-pressed:text-indigo-700 aria-pressed:shadow-sm"
              onClick={() => changeMode(Boolean(i))}>{label}</button>
          ))}
        </div>
      ))}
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

      {!confirmEmailNote && <form onSubmit={(e) => void handleSubmit(e)} className="mt-6 space-y-4">
        {!signedIn && <div className={returning ? "" : "grid gap-4 sm:grid-cols-2"}>
          {!returning && <label className="block text-xs font-semibold text-slate-700">
            Applicant Full Name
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
          </label>}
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
        </div>}

        <div className="grid gap-4 sm:grid-cols-2">
          <label className="block text-xs font-semibold text-slate-700">
            Company Name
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
            Industry
            <input
              maxLength={100}
              value={industry}
              onChange={(e) => setIndustry(e.target.value)}
              placeholder="Digital & AI Agency"
              className="mt-1 w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm"
            />
          </label>
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <label className="block text-xs font-semibold text-slate-700">
            Company Contact Email
            <input
              type="email"
              value={contactEmail}
              onChange={(e) => setContactEmail(e.target.value)}
              placeholder="ops@agency.com"
              className="mt-1 w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm"
            />
          </label>
          <label className="block text-xs font-semibold text-slate-700">
            Company Phone (optional)
            <input
              maxLength={40}
              value={contactPhone}
              onChange={(e) => setContactPhone(e.target.value)}
              placeholder="+1 555-0100"
              className="mt-1 w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm"
            />
          </label>
        </div>

        <label className="block text-xs font-semibold text-slate-700">
          Company Description
          <textarea
            rows={2}
            maxLength={2000}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Briefly describe your services and intended client workflow."
            className="mt-1 w-full rounded-xl border border-slate-300 px-3.5 py-2 text-sm"
          />
        </label>

        {!signedIn && <div className={returning ? "" : "grid gap-4 sm:grid-cols-2"}>
          <div>
            <div className="flex items-center justify-between">
              <label htmlFor="register-password" className="block text-xs font-semibold text-slate-700">
                {returning ? "Existing password" : "Password (8+ chars)"}
              </label>
              <button
                type="button"
                className="text-xs font-medium text-indigo-700 hover:underline"
                onClick={() => setShow(!show)}
              >
                {show ? "Hide" : "Show"}
              </button>
            </div>
            <input
              id="register-password"
              type={show ? "text" : "password"}
              minLength={returning ? 1 : 8}
              maxLength={128}
              required
              autoComplete={returning ? "current-password" : "new-password"}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="mt-1 w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm"
            />
          </div>
          {!returning && <label className="block text-xs font-semibold text-slate-700">
            Confirm Password
            <input
              type={show ? "text" : "password"}
              minLength={8}
              maxLength={128}
              required
              autoComplete="new-password"
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              className="mt-1 w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm"
            />
          </label>}
          {returning && <Link href="/forgot-password" className="text-sm text-indigo-700 underline">Forgot password?</Link>}
        </div>}

        <button
          type="submit"
          disabled={busy || auth.status === "loading"}
          className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 py-2.5 text-sm font-semibold text-white shadow-sm disabled:opacity-50"
        >
          {busy ? "Submitting application..." : returning && !signedIn ? "Sign in and submit application" : "Submit Company Application"}
          <ArrowRight className="h-4 w-4" />
        </button>
      </form>}

      {!signedIn && !confirmEmailNote && <p className="mt-5 text-center text-xs text-slate-500">
        Already have a workspace or pending application?{" "}
        <Link href="/login" className="font-semibold text-indigo-600 hover:underline">
          Sign in
        </Link>
      </p>}
    </div>
  );
}
