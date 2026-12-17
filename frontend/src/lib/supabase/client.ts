import { createBrowserClient } from "@supabase/ssr";
import { publicEnv } from "@/lib/env";

type BrowserSupabaseClient = ReturnType<typeof createBrowserClient>;

let cachedBrowserClient: BrowserSupabaseClient | null = null;

export function isSupabasePublicConfigured(): boolean {
  return (
    Boolean(publicEnv.supabaseUrl) &&
    Boolean(publicEnv.supabaseAnonKey) &&
    !publicEnv.supabaseUrl.includes("your-project-ref") &&
    !publicEnv.supabaseAnonKey.startsWith("your-")
  );
}

export function createSupabaseBrowserClient(): BrowserSupabaseClient | null {
  if (!isSupabasePublicConfigured()) {
    return null;
  }
  if (!cachedBrowserClient) {
    cachedBrowserClient = createBrowserClient(
      publicEnv.supabaseUrl,
      publicEnv.supabaseAnonKey
    );
  }
  return cachedBrowserClient;
}
