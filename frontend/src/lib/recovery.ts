import { createClient } from "@supabase/supabase-js";

export function recoveryTokens(hash: string) {
  const p = new URLSearchParams(hash.replace(/^#/, ""));
  const access_token = p.get("access_token");
  const refresh_token = p.get("refresh_token");
  if (p.has("error") || p.get("type") !== "recovery" || !access_token || !refresh_token) return null;
  return { access_token, refresh_token };
}

export async function verifyRecovery(url: string, key: string, hash: string) {
  const tokens = recoveryTokens(hash);
  if (!tokens) throw new Error("Invalid recovery link");
  const client = createClient(url, key, {
    auth: {
      storageKey: "clientmind-recovery",
      persistSession: false,
      autoRefreshToken: false,
      detectSessionInUrl: false,
    },
  });
  // Validate the original token before setSession can silently refresh an expired link.
  const verified = await client.auth.getUser(tokens.access_token);
  if (!verified.data.user || verified.error) throw new Error("Invalid recovery token");
  const { data, error } = await client.auth.setSession(tokens);
  if (error || data.user?.id !== verified.data.user.id) throw new Error("Invalid session");
  return client.auth;
}

export function passwordError(password: string, confirmation: string) {
  if (password.length < 8) return "Use at least 8 characters.";
  if (password !== confirmation) return "The passwords don’t match. Try again.";
  return "";
}
