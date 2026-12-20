"use client";

import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import {
  ApiError,
  apiFetch,
  configureApiAuthAdapter,
} from "@/lib/api/client";
import {
  getSelectedBusinessId,
  saveSelectedBusinessId,
} from "@/lib/auth-client";
import { publicEnv } from "@/lib/env";
import { createSupabaseBrowserClient } from "@/lib/supabase/client";
import type {
  AuthSessionResponse,
  MeResponse,
  MessageResponse,
  RegisterRequest,
  UserProfileApi,
  WorkspaceMembershipApi,
} from "@/types/api";

export { isSafeInternalPath } from "@/lib/navigation";

export type AuthStatus =
  | "loading"
  | "authenticated"
  | "unauthenticated"
  | "error";

interface AuthSessionContextValue {
  status: AuthStatus;
  explicitLogout: boolean;
  isDemoMode: boolean;
  canToggleDemo: boolean;
  user: UserProfileApi | null;
  activeWorkspace: WorkspaceMembershipApi | null;
  memberships: WorkspaceMembershipApi[];
  selectedBusinessId: string | null;
  isPlatformCeo: boolean;
  accountState: "active" | "suspended";
  aal: string;
  mfaVerified: boolean;
  hasPendingApplication: boolean;
  hasActivationPending: boolean;
  recommendedDestination: string;
  error: string | null;
  refreshAuthSession: () => Promise<MeResponse | null>;
  login: (email: string, password: string) => Promise<AuthSessionResponse & { me?: MeResponse | null }>;
  register: (payload: RegisterRequest) => Promise<AuthSessionResponse>;
  requestPasswordRecovery: (email: string, redirectTo?: string) => Promise<string>;
  acceptInvitation: (token: string) => Promise<WorkspaceMembershipApi>;
  acceptActivation: (token: string) => Promise<WorkspaceMembershipApi>;
  selectWorkspace: (businessId: string) => Promise<void>;
  signOut: () => Promise<void>;
  enterDemoMode: () => void;
  exitDemoMode: () => void;
}

const AuthSessionContext = createContext<AuthSessionContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const canToggleDemo = process.env.NODE_ENV !== "production";
  const [explicitLogout, setExplicitLogout] = useState(false);
  const [isDemoMode, setIsDemoMode] = useState<boolean>(publicEnv.enableDemoMode);
  const [status, setStatus] = useState<AuthStatus>(
    publicEnv.enableDemoMode ? "authenticated" : "loading"
  );
  const [user, setUser] = useState<UserProfileApi | null>(null);
  const [activeWorkspace, setActiveWorkspace] =
    useState<WorkspaceMembershipApi | null>(null);
  const [memberships, setMemberships] = useState<WorkspaceMembershipApi[]>([]);
  const [isPlatformCeo, setIsPlatformCeo] = useState<boolean>(false);
  const [accountState, setAccountState] = useState<"active" | "suspended">("active");
  const [aal, setAal] = useState<string>("aal1");
  const [mfaVerified, setMfaVerified] = useState<boolean>(false);
  const [hasPendingApplication, setHasPendingApplication] = useState<boolean>(false);
  const [hasActivationPending, setHasActivationPending] = useState<boolean>(false);
  const [recommendedDestination, setRecommendedDestination] = useState<string>("/");
  const [selectedBusinessId, setSelectedBusinessId] = useState<string | null>(() =>
    getSelectedBusinessId()
  );
  const [error, setError] = useState<string | null>(null);

  const memoryTokenRef = useRef<string | null>(null);
  const selectedBusinessIdRef = useRef<string | null>(selectedBusinessId);
  selectedBusinessIdRef.current = selectedBusinessId;

  const clearClientAuth = useCallback(() => {
    memoryTokenRef.current = null;
    selectedBusinessIdRef.current = null;
    setSelectedBusinessId(null);
    saveSelectedBusinessId(null);
    setUser(null);
    setActiveWorkspace(null);
    setMemberships([]);
    setIsPlatformCeo(false);
    setAccountState("active");
    setAal("aal1");
    setMfaVerified(false);
    setHasPendingApplication(false);
    setHasActivationPending(false);
    setRecommendedDestination("/");
    setStatus("unauthenticated");
  }, []);

  const persistBusinessPreference = useCallback((businessId: string | null) => {
    selectedBusinessIdRef.current = businessId;
    setSelectedBusinessId(businessId);
    saveSelectedBusinessId(businessId);
  }, []);

  const syncSupabaseSession = useCallback(
    async (accessToken: string | null, refreshToken: string | null) => {
      memoryTokenRef.current = accessToken;
      const supabase = createSupabaseBrowserClient();
      if (supabase && accessToken && refreshToken) {
        try {
          await supabase.auth.setSession({
            access_token: accessToken,
            refresh_token: refreshToken,
          });
        } catch {
          // Keep in-memory token active when browser storage/cookies are restricted.
        }
      }
    },
    []
  );

  // Configure centralized apiFetch adapter once on mount / demo change.
  useEffect(() => {
    configureApiAuthAdapter({
      getAccessToken: async () => {
        const supabase = createSupabaseBrowserClient();
        if (supabase) {
          try {
            const { data } = await supabase.auth.getSession();
            if (data.session?.access_token) {
              memoryTokenRef.current = data.session.access_token;
              return data.session.access_token;
            }
          } catch {
            // fallback to in-memory token ref
          }
        }
        return memoryTokenRef.current;
      },
      refreshAccessToken: async () => {
        const supabase = createSupabaseBrowserClient();
        if (!supabase) return null;
        try {
          const { data, error: refreshError } = await supabase.auth.refreshSession();
          if (refreshError || !data.session?.access_token) {
            return null;
          }
          memoryTokenRef.current = data.session.access_token;
          return data.session.access_token;
        } catch {
          return null;
        }
      },
      getBusinessId: () => selectedBusinessIdRef.current,
      onUnauthorized: () => {
        clearClientAuth();
        setError("Your session expired or is no longer valid. Please sign in again.");
      },
    });
  }, [clearClientAuth]);

  const refreshAuthSession = useCallback(async (): Promise<MeResponse | null> => {
    if (isDemoMode) return null;
    setError(null);
    try {
      const me = await apiFetch<MeResponse>("/auth/me");
      setUser(me.user);
      setMemberships(me.memberships);
      setActiveWorkspace(me.active_workspace);
      setIsPlatformCeo(Boolean(me.is_platform_ceo));
      setAccountState(me.account_state ?? "active");
      setAal(me.aal ?? "aal1");
      setMfaVerified(Boolean(me.mfa_verified));
      setHasPendingApplication(Boolean(me.has_pending_application));
      setHasActivationPending(Boolean(me.has_activation_pending));
      setRecommendedDestination(me.recommended_destination ?? "/");
      if (me.active_workspace) {
        persistBusinessPreference(me.active_workspace.business_id);
      } else {
        persistBusinessPreference(null);
      }
      setStatus("authenticated");
      return me;
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        clearClientAuth();
        return null;
      }
      if (err instanceof ApiError && err.status === 403 && selectedBusinessIdRef.current) {
        // Selected workspace preference may belong to a revoked/archived business; retry without X-Business-Id.
        persistBusinessPreference(null);
        try {
          const fallbackMe = await apiFetch<MeResponse>("/auth/me");
          setUser(fallbackMe.user);
          setMemberships(fallbackMe.memberships);
          setActiveWorkspace(fallbackMe.active_workspace);
          setIsPlatformCeo(Boolean(fallbackMe.is_platform_ceo));
          setAccountState(fallbackMe.account_state ?? "active");
          setAal(fallbackMe.aal ?? "aal1");
          setMfaVerified(Boolean(fallbackMe.mfa_verified));
          setHasPendingApplication(Boolean(fallbackMe.has_pending_application));
          setHasActivationPending(Boolean(fallbackMe.has_activation_pending));
          setRecommendedDestination(fallbackMe.recommended_destination ?? "/");
          if (fallbackMe.active_workspace) {
            persistBusinessPreference(fallbackMe.active_workspace.business_id);
          }
          setStatus("authenticated");
          return fallbackMe;
        } catch (retryErr) {
          const msg =
            retryErr instanceof Error ? retryErr.message : "Failed to verify session.";
          setError(msg);
          setStatus("error");
          return null;
        }
      }
      const message =
        err instanceof Error ? err.message : "Unable to load authenticated workspace.";
      setError(message);
      setStatus("error");
      return null;
    }
  }, [clearClientAuth, isDemoMode, persistBusinessPreference]);

  useEffect(() => {
    // Never import a recovery session into the normal workspace client.
    const { pathname, hash, search } = window.location;
    if (pathname === "/reset-password") return;
    if (pathname === "/" || pathname === "/login") {
      const params = new URLSearchParams(hash.slice(1));
      if (params.get("type") === "recovery" || params.get("error_code") === "otp_expired") {
        window.location.replace("/reset-password" + hash);
        return;
      }
      if (new URLSearchParams(search).has("code") && pathname === "/login") {
        // Legacy server PKCE links cannot be exchanged in this browser.
        window.location.replace("/reset-password");
        return;
      }
    }
    if (isDemoMode) {
      setStatus("authenticated");
      setError(null);
      return;
    }

    let cancelled = false;
    const supabase = createSupabaseBrowserClient();

    async function bootstrap() {
      setStatus("loading");
      let token = memoryTokenRef.current;
      if (supabase) {
        try {
          const { data } = await supabase.auth.getSession();
          token = data.session?.access_token ?? token;
          if (token) {
            memoryTokenRef.current = token;
          }
        } catch {
          // ignore
        }
      }
      if (cancelled) return;
      if (!token) {
        clearClientAuth();
        return;
      }
      await refreshAuthSession();
    }

    void bootstrap();

    const subscription = supabase?.auth.onAuthStateChange((event, session) => {
      if (event === "SIGNED_OUT") {
        clearClientAuth();
      } else if (session?.access_token) {
        memoryTokenRef.current = session.access_token;
      }
    }).data.subscription;

    return () => {
      cancelled = true;
      subscription?.unsubscribe();
    };
  }, [clearClientAuth, isDemoMode, refreshAuthSession]);

  const login = useCallback(
    async (
      email: string,
      password: string
    ): Promise<AuthSessionResponse & { me?: MeResponse | null }> => {
      setError(null);
      setExplicitLogout(false);
      const res = await apiFetch<AuthSessionResponse>("/auth/login", {
        method: "POST",
        body: JSON.stringify({ email: email.trim(), password }),
      });
      setIsDemoMode(false);
      await syncSupabaseSession(res.access_token, res.refresh_token);
      persistBusinessPreference(res.workspace?.business_id ?? null);
      setUser(res.user);
      setMemberships(res.memberships);
      setActiveWorkspace(res.workspace);
      setStatus("authenticated");
      const me = await refreshAuthSession().catch(() => null);
      return { ...res, me };
    },
    [persistBusinessPreference, refreshAuthSession, syncSupabaseSession]
  );

  const register = useCallback(
    async (payload: RegisterRequest): Promise<AuthSessionResponse> => {
      setError(null);
      const res = await apiFetch<AuthSessionResponse>("/auth/register", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      setIsDemoMode(false);
      if (res.requires_email_confirmation || !res.access_token) {
        clearClientAuth();
        return res;
      }
      await syncSupabaseSession(res.access_token, res.refresh_token);
      persistBusinessPreference(res.workspace?.business_id ?? null);
      setUser(res.user);
      setMemberships(res.memberships);
      setActiveWorkspace(res.workspace);
      setStatus("authenticated");
      return res;
    },
    [clearClientAuth, persistBusinessPreference, syncSupabaseSession]
  );

  const requestPasswordRecovery = useCallback(
    async (email: string, redirectTo?: string): Promise<string> => {
      const res = await apiFetch<MessageResponse>("/auth/password-recovery", {
        method: "POST",
        body: JSON.stringify({
          email: email.trim(),
          redirect_to: redirectTo ?? null,
        }),
      });
      return res.message;
    },
    []
  );

  const acceptInvitation = useCallback(
    async (token: string): Promise<WorkspaceMembershipApi> => {
      const membership = await apiFetch<WorkspaceMembershipApi>(
        "/businesses/invitations/accept",
        {
          method: "POST",
          body: JSON.stringify({ token: token.trim() }),
        }
      );
      persistBusinessPreference(membership.business_id);
      await refreshAuthSession();
      return membership;
    },
    [persistBusinessPreference, refreshAuthSession]
  );

  const acceptActivation = useCallback(
    async (token: string): Promise<WorkspaceMembershipApi> => {
      const membership = await apiFetch<WorkspaceMembershipApi>("/activations/accept", {
        method: "POST",
        body: JSON.stringify({ token: token.trim() }),
      });
      persistBusinessPreference(membership.business_id);
      await refreshAuthSession();
      return membership;
    },
    [persistBusinessPreference, refreshAuthSession]
  );

  const selectWorkspace = useCallback(
    async (businessId: string): Promise<void> => {
      if (businessId === selectedBusinessIdRef.current) return;
      // Unmount the previous workspace's forms while resolving the new membership.
      setStatus("loading");
      persistBusinessPreference(businessId);
      await refreshAuthSession();
    },
    [persistBusinessPreference, refreshAuthSession]
  );

  const signOut = useCallback(async (): Promise<void> => {
    setExplicitLogout(true);
    try {
      if (!isDemoMode && memoryTokenRef.current) {
        await apiFetch<MessageResponse>("/auth/logout", { method: "POST" });
      }
    } catch {
      // Proceed with local Supabase + client sign-out even if server revocation fails.
    } finally {
      const supabase = createSupabaseBrowserClient();
      if (supabase) {
        try {
          await supabase.auth.signOut();
        } catch {
          // ignore
        }
      }
      clearClientAuth();
    }
  }, [clearClientAuth, isDemoMode]);

  const enterDemoMode = useCallback(() => {
    if (!canToggleDemo) return;
    setError(null);
    setIsDemoMode(true);
    setStatus("authenticated");
  }, [canToggleDemo]);

  const exitDemoMode = useCallback(() => {
    setIsDemoMode(false);
    setError(null);
    if (!memoryTokenRef.current) {
      clearClientAuth();
    } else {
      void refreshAuthSession();
    }
  }, [clearClientAuth, refreshAuthSession]);

  const value = useMemo<AuthSessionContextValue>(
    () => ({
      status,
      explicitLogout,
      isDemoMode,
      canToggleDemo,
      user,
      activeWorkspace,
      memberships,
      selectedBusinessId,
      isPlatformCeo,
      accountState,
      aal,
      mfaVerified,
      hasPendingApplication,
      hasActivationPending,
      recommendedDestination,
      error,
      refreshAuthSession,
      login,
      register,
      requestPasswordRecovery,
      acceptInvitation,
      acceptActivation,
      selectWorkspace,
      signOut,
      enterDemoMode,
      exitDemoMode,
    }),
    [
      status,
      explicitLogout,
      isDemoMode,
      canToggleDemo,
      user,
      activeWorkspace,
      memberships,
      selectedBusinessId,
      isPlatformCeo,
      accountState,
      aal,
      mfaVerified,
      hasPendingApplication,
      hasActivationPending,
      recommendedDestination,
      error,
      refreshAuthSession,
      login,
      register,
      requestPasswordRecovery,
      acceptInvitation,
      acceptActivation,
      selectWorkspace,
      signOut,
      enterDemoMode,
      exitDemoMode,
    ]
  );

  return (
    <AuthSessionContext.Provider value={value}>
      {children}
    </AuthSessionContext.Provider>
  );
}

export function useAuthSession(): AuthSessionContextValue {
  const ctx = useContext(AuthSessionContext);
  if (!ctx) {
    throw new Error("useAuthSession must be used inside AuthProvider");
  }
  return ctx;
}
