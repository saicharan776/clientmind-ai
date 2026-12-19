import type { NextConfig } from "next";

if (process.env.VERCEL_GIT_COMMIT_REF === "codex/staging" &&
    (process.env.NEXT_PUBLIC_SUPABASE_URL !== "https://oaftxnopvfwvdkiefbjw.supabase.co" ||
     !/^https:\/\/clientmind-qa-api(-[a-z0-9]+)?\.onrender\.com\/api\/v1$/.test(process.env.NEXT_PUBLIC_API_BASE_URL ?? ""))) {
  throw new Error("Configure isolated QA endpoints before building the staging branch.");
}

// Validate before Next.js can inline a key into a browser bundle.
const key = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY?.trim();
if (key && !key.startsWith("your-") && !/^sb_publishable_[A-Za-z0-9_-]+$/.test(key)) {
  let anonymous = false;
  try {
    const parts = key.split(".");
    anonymous = parts.length === 3 &&
      JSON.parse(Buffer.from(parts[1], "base64url").toString("utf8")).role === "anon";
  } catch {
    anonymous = false;
  }
  if (!anonymous) throw new Error("Only a Supabase publishable or legacy anon key is allowed in the frontend.");
}

const nextConfig: NextConfig = {
  reactStrictMode: true,
};

export default nextConfig;
