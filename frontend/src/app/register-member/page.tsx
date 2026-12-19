"use client";

import React, { FormEvent, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowRight, UserPlus } from "lucide-react";
import { ApiError } from "@/lib/api/client";
import { registerMemberAccount } from "@/lib/api/portal";
import { useAuthSession } from "@/hooks/useAuthSession";
import type { EmployeeSpecialty } from "@/types/api";

export default function RegisterMemberPage() {
  const router = useRouter();
  const auth = useAuthSession();

  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [kind, setKind] = useState<"client" | "employee">("client");
  const [specialty, setSpecialty] = useState<EmployeeSpecialty>("general");
  const [companySlug, setCompanySlug] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [doneMsg, setDoneMsg] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (password !== confirmPassword) {
      setError("Passwords must match exactly.");
      return;
    }
    setBusy(true);
    try {
      const res = await registerMemberAccount({
        email: email.trim(),
        password,
        full_name: fullName.trim(),
        kind,
        specialty: kind === "employee" ? specialty : null,
        company_slug: companySlug.trim() || null,
        message: message.trim() || null,
      });
      if (res.requires_email_confirmation || !res.access_token) {
        setDoneMsg(
          "Account created. Check your email to confirm your address before signing in."
        );
      } else {
        await auth.login(email.trim(), password);
        router.push("/connections");
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Registration failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-lg rounded-3xl border border-slate-200 bg-white p-8 shadow-lg">
      <div className="flex items-center gap-2 text-indigo-700">
        <UserPlus className="h-5 w-5" />
        <span className="text-xs font-semibold uppercase tracking-wider">
          Member &amp; Client Account
        </span>
      </div>
      <h1 className="mt-2 text-2xl font-bold text-slate-900">
        Join a Company on ClientMind AI
      </h1>
      <p className="mt-1 text-xs text-slate-600">
        Create your personal account as an Employee or Client Portal user and optionally request
        connection to a company slug.
      </p>

      {error ? (
        <div
          role="alert"
          className="mt-4 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs font-medium text-rose-800"
        >
          {error}
        </div>
      ) : null}

      {doneMsg ? (
        <div className="mt-4 rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-xs text-emerald-900">
          <p className="font-semibold">{doneMsg}</p>
          <Link href="/login" className="mt-2 inline-block font-semibold underline">
            Return to Sign In
          </Link>
        </div>
      ) : (
        <form onSubmit={(e) => void handleSubmit(e)} className="mt-5 space-y-3.5">
          <div>
            <label className="block text-xs font-semibold text-slate-700">Full Name</label>
            <input
              required
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-700">Email</label>
            <input
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="block text-xs font-semibold text-slate-700">Password</label>
              <input
                type="password"
                required
                minLength={8}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700">
                Confirm Password
              </label>
              <input
                type="password"
                required
                minLength={8}
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="block text-xs font-semibold text-slate-700">Account Type</label>
              <select
                value={kind}
                onChange={(e) => setKind(e.target.value as "client" | "employee")}
                className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
              >
                <option value="client">Client Portal</option>
                <option value="employee">Team Employee</option>
              </select>
            </div>
            {kind === "employee" ? (
              <div>
                <label className="block text-xs font-semibold text-slate-700">Specialty</label>
                <select
                  value={specialty}
                  onChange={(e) => setSpecialty(e.target.value as EmployeeSpecialty)}
                  className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
                >
                  <option value="general">General</option>
                  <option value="project_manager">Project Manager</option>
                  <option value="developer">Developer</option>
                  <option value="designer">Designer</option>
                  <option value="support">Support</option>
                </select>
              </div>
            ) : (
              <div>
                <label className="block text-xs font-semibold text-slate-700">
                  Company Slug (optional)
                </label>
                <input
                  value={companySlug}
                  onChange={(e) => setCompanySlug(e.target.value)}
                  placeholder="acme-studio-123"
                  className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
            )}
          </div>

          {kind === "employee" ? (
            <div>
              <label className="block text-xs font-semibold text-slate-700">
                Company Slug (optional)
              </label>
              <input
                value={companySlug}
                onChange={(e) => setCompanySlug(e.target.value)}
                placeholder="acme-studio-123"
                className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
          ) : null}

          <div>
            <label className="block text-xs font-semibold text-slate-700">
              Connection Note (optional)
            </label>
            <input
              value={message}
              onChange={(e) => setMessage(e.target.value)}
              placeholder="Mention your company or project reference..."
              className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
            />
          </div>

          <button
            type="submit"
            disabled={busy}
            className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-indigo-600 py-2.5 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
          >
            {busy ? "Creating Account..." : "Create Account"}
            <ArrowRight className="h-4 w-4" />
          </button>
        </form>
      )}

      <div className="mt-5 flex flex-wrap justify-between gap-2 border-t border-slate-100 pt-4 text-xs text-slate-500">
        <Link href="/login" className="hover:text-indigo-600 hover:underline">
          Already have an account? Sign in
        </Link>
        <Link href="/register" className="font-semibold text-indigo-600 hover:underline">
          Register a new company instead
        </Link>
      </div>
    </div>
  );
}
