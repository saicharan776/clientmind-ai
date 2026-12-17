import { apiFetch } from "@/lib/api/client";

const BUSINESS_KEY = "clientmind_selected_business_id";

export function saveSelectedBusinessId(businessId: string | null) {
  if (typeof window === "undefined") return;
  try {
    if (businessId) {
      window.localStorage.setItem(BUSINESS_KEY, businessId);
    } else {
      window.localStorage.removeItem(BUSINESS_KEY);
    }
  } catch {
    // ignore browser storage restrictions
  }
}

export function getSelectedBusinessId(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage.getItem(BUSINESS_KEY);
  } catch {
    return null;
  }
}

/**
 * Legacy helper retained without storing static access tokens in localStorage.
 * Access tokens remain managed by Supabase SSR session or in-memory auth state.
 */
export function saveAuthSession(_accessToken: string | null, businessId?: string | null) {
  saveSelectedBusinessId(businessId ?? null);
}

export function clearAuthSession() {
  saveSelectedBusinessId(null);
}

export function getStoredToken(): string | null {
  return null;
}

export function getStoredBusinessId(): string | null {
  return getSelectedBusinessId();
}

export async function apiRequest<T>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  return apiFetch<T>(path, options);
}
