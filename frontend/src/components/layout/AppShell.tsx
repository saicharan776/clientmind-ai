"use client";

import Link from "next/link";
import { ReactNode, useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { AlertCircle, Building2, LogOut, RefreshCw, ShieldAlert } from "lucide-react";
import { useAuthSession } from "@/hooks/useAuthSession";
import { useClientMind } from "@/hooks/useClientMindStore";
import { PortalView } from "@/components/portal/PortalView";
import { Sidebar } from "./Sidebar";
import { TopBar } from "./TopBar";
import { PlatformChallenge } from "@/components/platform/PlatformChallenge";
import { ToastStack } from "@/components/ui/ToastStack";

const PUBLIC_ROUTES = new Set([
  "/login",
  "/register",
  "/register-member",
  "/forgot-password",
  "/reset-password",
  "/accept-invite",
  "/join",
  "/activate",
]);

export function AppShell({ children }: { children: ReactNode }) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const auth = useAuthSession();
  const { activeRole } = useClientMind();
  const pathname = usePathname();
  const router = useRouter();

  const isPublicRoute = PUBLIC_ROUTES.has(pathname);

  useEffect(() => {
    if (
      !auth.isDemoMode &&
      !isPublicRoute &&
      auth.status === "unauthenticated"
    ) {
      if (auth.explicitLogout) {
        router.replace("/login");
        return;
      }
      // Server-initiated signup returns a code the browser cannot exchange.
      // Never copy it into the login return URL.
      if (pathname === "/" && new URLSearchParams(window.location.search).has("code")) {
        router.replace("/login?confirmed=1");
        return;
      }
      const nextTarget =
        typeof window !== "undefined"
          ? `${window.location.pathname}${window.location.search}`
          : pathname;
      router.replace(`/login?next=${encodeURIComponent(nextTarget)}`);
    }
  }, [auth.explicitLogout, auth.isDemoMode, auth.status, isPublicRoute, pathname, router]);

  if (
    pathname === "/reset-password" ||
    pathname === "/join" ||
    pathname === "/activate" ||
    (!auth.isDemoMode && isPublicRoute)
  ) {
    return (
      <div className="min-h-screen bg-[#F6F7FC] text-slate-900">
        <main id="main-content" className="mx-auto max-w-7xl px-4 py-10 sm:px-6 lg:px-8">
          {children}
        </main>
        <ToastStack />
      </div>
    );
  }

  if (!auth.isDemoMode && auth.status === "loading") {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#F6F7FC] text-slate-700">
        <div role="status" className="rounded-2xl border border-slate-200 bg-white px-6 py-5 text-sm font-medium shadow-xs">
          Verifying workspace session...
        </div>
        <ToastStack />
      </div>
    );
  }

  if (!auth.isDemoMode && auth.status === "unauthenticated") {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#F6F7FC] text-slate-700">
        <div className="rounded-2xl border border-slate-200 bg-white px-6 py-5 text-center text-sm shadow-xs">
          <p className="font-medium">Authentication required.</p>
          <Link
            href="/login"
            className="mt-3 inline-block rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white"
          >
            Go to Sign in
          </Link>
        </div>
        <ToastStack />
      </div>
    );
  }

  if (!auth.isDemoMode && auth.status === "error") {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#F6F7FC] px-4 text-slate-800">
        <div
          role="alert"
          className="max-w-md rounded-2xl border border-rose-200 bg-white p-6 text-center shadow-sm"
        >
          <AlertCircle className="mx-auto h-8 w-8 text-rose-600" />
          <h1 className="mt-3 text-base font-semibold text-slate-900">
            Unable to Verify Workspace Session
          </h1>
          <p className="mt-1.5 text-xs text-slate-600">
            {auth.error ?? "Backend session bootstrap failed."}
          </p>
          <div className="mt-5 flex justify-center gap-3">
            <button
              type="button"
              onClick={() => void auth.refreshAuthSession()}
              className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Retry
            </button>
            <Link
              href="/login"
              className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-700"
            >
              Sign in
            </Link>
          </div>
        </div>
        <ToastStack />
      </div>
    );
  }

  if (!auth.isDemoMode && auth.status === "authenticated" && auth.accountState === "suspended") {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#F6F7FC] px-4 text-slate-800">
        <div role="alert" className="max-w-md rounded-2xl border border-rose-200 bg-white p-7 text-center shadow-sm">
          <ShieldAlert className="mx-auto h-9 w-9 text-rose-600" />
          <h1 className="mt-3 text-lg font-bold text-slate-900">Account Suspended</h1>
          <p className="mt-1.5 text-xs text-slate-600">
            Access for <strong>{auth.user?.email}</strong> is currently suspended by platform administration.
          </p>
          <button
            type="button"
            onClick={() => void auth.signOut().then(() => router.push("/login"))}
            className="mt-5 inline-flex items-center gap-1.5 rounded-xl bg-rose-600 px-4 py-2 text-xs font-semibold text-white"
          >
            <LogOut className="h-3.5 w-3.5" />
            Sign out
          </button>
        </div>
        <ToastStack />
      </div>
    );
  }

  const isPlatformPath = pathname === "/platform" || pathname.startsWith("/platform/");
  if (isPlatformPath && !auth.isDemoMode && !auth.isPlatformCeo && auth.activeWorkspace) {
    return (
      <main className="mx-auto max-w-lg p-8">
        <h1 className="text-xl font-semibold">Platform administrator access required</h1>
        <Link href="/" className="mt-4 inline-block text-indigo-700 underline">Return to workspace</Link>
      </main>
    );
  }
  if (isPlatformPath && auth.isPlatformCeo && !auth.mfaVerified && !auth.isDemoMode) {
    return <PlatformChallenge />;
  }
  const isApplicantPath = pathname === "/applications" || pathname === "/connections";

  if (
    !auth.isDemoMode &&
    auth.status === "authenticated" &&
    !auth.activeWorkspace &&
    !(auth.isPlatformCeo && isPlatformPath) &&
    !isApplicantPath
  ) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#F6F7FC] px-4 text-slate-800">
        <div className="max-w-md rounded-2xl border border-slate-200 bg-white p-7 text-center shadow-sm">
          <Building2 className="mx-auto h-8 w-8 text-indigo-600" />
          <h1 className="mt-3 text-lg font-bold text-slate-900">
            {auth.isPlatformCeo
              ? "Platform CEO Signed In"
              : auth.hasActivationPending
                ? "Workspace Activation Required"
                : auth.hasPendingApplication
                  ? "Company Application Under Review"
                  : "No Active Workspace"}
          </h1>
          <p className="mt-1.5 text-xs text-slate-600">
            Signed in as <strong>{auth.user?.email}</strong>
            {auth.isPlatformCeo
              ? ". Open the Platform CEO portal to oversee companies and platform health."
              : auth.hasActivationPending
                ? ". Your company has been approved — complete workspace activation to begin."
                : auth.hasPendingApplication
                  ? ". Your company application is pending Platform CEO approval."
                  : ", and no active business membership is linked yet."}
          </p>
          <div className="mt-5 flex flex-wrap justify-center gap-2.5">
            {auth.isPlatformCeo ? (
              <Link
                href="/platform"
                className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white"
              >
                Open Platform CEO Portal
              </Link>
            ) : (
              <>
                <Link
                  href="/applications"
                  className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white"
                >
                  Application &amp; Activation Status
                </Link>
                <Link
                  href="/connections"
                  className="rounded-xl border border-indigo-200 bg-indigo-50 px-4 py-2 text-xs font-semibold text-indigo-700"
                >
                  Request Company Connection
                </Link>
                <Link
                  href="/accept-invite"
                  className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-700"
                >
                  Accept Invitation
                </Link>
              </>
            )}
            <button
              type="button"
              onClick={() => void auth.signOut().then(() => router.push("/login"))}
              className="inline-flex items-center gap-1 rounded-xl border border-rose-200 px-4 py-2 text-xs font-semibold text-rose-700"
            >
              <LogOut className="h-3.5 w-3.5" />
              Sign out
            </button>
          </div>
          {!auth.isPlatformCeo && (
            <details className="mt-5 text-left text-sm">
              <summary className="cursor-pointer font-semibold">Account security</summary>
              {auth.mfaVerified ? <p role="status">Authenticator verified.</p> : <PlatformChallenge accountSetup />}
            </details>
          )}
        </div>
        <ToastStack />
      </div>
    );
  }

  const limited =
    (auth.isDemoMode ? activeRole : auth.activeWorkspace?.role) === "client" &&
    ![
      ...(auth.isDemoMode ? ["/", "/clients", "/interactions", "/commitments"] : ["/"]),
      "/portal",
      "/projects",
      "/inbox",
      "/analytics",
      "/login",
      "/forgot-password",
      "/accept-invite",
    ].includes(pathname) &&
    !pathname.startsWith("/projects/");

  return (
    <div className="flex min-h-screen bg-[#F6F7FC] text-slate-900">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-50 focus:rounded-xl focus:bg-indigo-600 focus:px-4 focus:py-2 focus:text-xs focus:font-semibold focus:text-white"
      >
        Skip to main content
      </a>
      <Sidebar mobileOpen={mobileOpen} onCloseMobile={() => setMobileOpen(false)} />
      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar onOpenMobileNav={() => setMobileOpen(true)} />
        <main
          key={JSON.stringify([auth.activeWorkspace?.business_id, auth.activeWorkspace?.role,
            auth.activeWorkspace?.access_kind, auth.activeWorkspace?.capabilities])}
          id="main-content" tabIndex={-1} className="flex-1 overflow-y-auto focus:outline-none">
          <div className="mx-auto max-w-7xl px-4 py-6 sm:px-6 lg:px-8">
            {limited ? (
              <>
                <p role="status" className="mb-4 rounded-xl border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs font-medium text-amber-900">
                  Restricted to staff accounts. Your isolated Client Portal is shown below.
                </p>
                <PortalView />
              </>
            ) : (
              children
            )}
          </div>
        </main>
      </div>
      <ToastStack />
    </div>
  );
}
