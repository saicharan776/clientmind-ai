# ClientMind AI — Phase 6.2C.12: Auth Recovery Inventory Template (Credential-Free)

**Purpose:** Document Supabase Auth settings and external dependencies that are **not** captured in PostgreSQL `pg_dump` backups.  
**Rule:** **NEVER** store real API keys, OAuth client secrets, SMTP passwords, private signing keys, or user PII/tokens in this repository. Store actual secret values only in an encrypted password manager / restricted external secret vault.

---

## 1. Staging / Environment Reference Inventory

| Field | Value / Source | Where Backed Up Externally |
|---|---|---|
| **Environment** | Staging (`pekzbvylferbhtnpaysu`) / Production (TBD) | IaC / Password Manager |
| **Supabase Project URL** | `https://<project-ref>.supabase.co` | Deployment Secret Store |
| **Site URL** | Supabase Dashboard -> Authentication -> URL Configuration | External Runbook (Non-Git) |
| **Redirect URLs Allowlist** | Exact frontend callback/reset URLs (staging & production domains) | External Runbook (Non-Git) |
| **Enabled Auth Providers** | Email/Password (confirm status noted); OAuth providers (none enabled by default unless configured) | Supabase Dashboard Export / Runbook |
| **OAuth Client Ownership** | Client IDs & Client Secrets owned by project owner in Google/GitHub/Azure consoles | Encrypted Secret Vault (NEVER in `pg_dump` or Git) |
| **SMTP / Email Delivery** | Built-in Supabase Auth mailer (rate-limited) or Custom SMTP host/port/sender/credential | Encrypted Secret Vault (NEVER in `pg_dump` or Git) |

---

## 2. Cryptographic, JWT & MFA Recovery Considerations

| Component | Technical Behavior in ClientMind AI | Recovery Limitation & Required Action |
|---|---|---|
| **JWT Signing & JWKS** | [security.py](file:///d:/ClientMind%20AI/backend/app/core/security.py#L97) verifies tokens via `{SUPABASE_URL}/auth/v1/.well-known/jwks.json` (ES256/RS256) with strict `iss` validation. | Signing private keys live in Supabase project auth config, outside Postgres dumps. Replacing a Supabase project issues a new JWKS and `SUPABASE_URL`; existing user sessions become invalid and `SUPABASE_URL`/`SUPABASE_ANON_KEY`/`SUPABASE_SERVICE_ROLE_KEY` must be rotated in deployment secrets. |
| **User UUIDs (`auth.users.id`)** | `0006_tenant_integrity.sql` enforces `public.users.id -> auth.users(id) ON DELETE RESTRICT`, linking workspaces, memberships, interactions, documents, and audit rows to exact Auth UUIDs. | Any cross-project recovery **must** preserve exact `auth.users.id` UUIDs (Dashboard Pro+ Restore-to-New-Project preserves UUIDs + `encrypted_password` + `auth.identities`; Admin API rebuilds require passing matching UUIDs and forcing password resets). |
| **Passwords & OAuth Identities** | `auth.users.encrypted_password` and `auth.identities` exist in direct `pg_dump`, owned by `supabase_auth_admin`. | Managed Supabase restricts direct superuser `pg_restore` into `auth.*`. Free tier lacks Pro+ Dashboard Restore-to-New-Project; fallback requires Admin API provisioning + user password reset. |
| **MFA Factors (`auth.mfa_factors`)** | Stored in `auth.mfa_factors` (`secret`, `factor_type`, `web_authn_credential`). | TOTP secrets and WebAuthn credentials are bound to relying-party/project state; outside Pro+ Dashboard Restore-to-New-Project, users must re-enroll MFA after account recovery. |

---

## 3. Required Administrative Access for Auth Recovery

- **Supabase Organization / Project Owner role** (Dashboard Auth URL, provider, SMTP, and Pro+ Restore-to-New-Project access).
- **Backend `SUPABASE_SERVICE_ROLE_KEY`** (never in frontend env vars or logs) for GoTrue Admin API operations (`auth.admin.list_users`, `sign_out`, recovery tooling).
- **External OAuth Developer Console & DNS/SMTP Admin access** to re-bind callback URLs and custom SMTP credentials after any project replacement.
