# ClientMind AI | Phase 6.2C independent review

16 December 2026. Decision **HOLD before 0001**. Source review and live read-only inventory completed. No migration was edited or executed. All six ordered steps, backup, runtime authorization and ES256 sign-in remain unverified.

## Live pre-migration evidence

At 14:46:15 UTC (20:16:15 IST), the Supabase SQL Editor returned PostgreSQL 17.12 on ClientMind-AI-Staging, project pekzbvylferbhtnpaysu. Dashboard branch label was **main Production**. This is the branch inside the named staging project. Confirm intended branch before any write. Only aggregate SELECT statements and a default grant read were run.

|Inventory|Observed|
|---|---|
|Public tables, views, sequences and other relations counted by baseline|0, also no public tables in dashboard|
|Matching application functions and custom Auth triggers|0 each|
|Auth users, Storage buckets and object metadata|0 each|
|Storage objects RLS and object policies|Enabled, 0 policies|
|Supabase migration history table|Absent|
|Other schemas outside baseline allowlist|None|
|Plan|Free. Scheduled backups page failed to load. No restore point or logical dump verified.|

The SQL Editor role postgres has public-schema table default privileges for anon, authenticated and service_role including SELECT, INSERT, UPDATE, DELETE, REFERENCES, TRIGGER, TRUNCATE and MAINTAIN. These are creation defaults, not proof of access through an API or of future effective permissions. The proposed revocations cover only three privileges on nine tables. Before execution, make the intended grants explicit at table creation in the same transaction. Keep API roles restricted until all checks pass. Resolve field-level visibility, especially clients.notes. Recheck the live baseline immediately before any write.

## Evidence boundary

Reviewed the 6.2A security report, 6.2B staging report and 6.2C runbook against migrations 0001 through 0005, verify-staging.sql, core/security.py, database/supabase_client.py, activity handlers and backup-staging.ps1. Both local Supabase URLs match project pekzbvylferbhtnpaysu. A historical API response and an empty REST specification do not prove a current empty catalog. No psql, pg_dump, pg_restore or Supabase CLI on PATH. Syntax and dependency inspection found no obvious statement delimiter or ordering error. No PostgreSQL parser or execution result is available. PostgreSQL version, grants and managed schema permissions remain material.

## Before the first statement that changes state

1. Confirm the dashboard organization, project ref, branch and staging designation. Keep signups and app traffic paused and exposed API access restricted through the entire sequence. 0001 creates tables before 0002 enables RLS. 0002's onboarding policy stays until 0005. If the environment cannot be isolated, hold.
2. Run database/check-6.2C-baseline.sql in the verified dashboard SQL Editor. Record timestamp, counts and flags only. Resolve other schemas, nonstandard triggers, existing policies, functions and any migration history before declaring an empty baseline. Check other application schemas, Auth and Storage inventory. The query is a screening check. A nonzero count is a review stop, never permission to delete.
3. Check Database > Backups for an actual usable restore point. If any data exists require a verified recoverable backup before DDL. For logical backup use compatible PostgreSQL clients and the existing TLS-verified service profile and backup script outside the repository, or the official Supabase CLI backup process. Confirm coverage of Auth, private schemas, roles and managed schemas. Check archive listing and checksum, rehearse restore in an isolated compatible target and compare inventories. Back up file contents separately. No profile, backup or recovery rehearsal is established by this report.
4. Resolve the design decisions below. Keep each mutation in its own explicit transaction, never combine stages. Record the exact file hash, UTC time, statement result, commit outcome and catalog evidence. Await operator confirmation after each step. Run only the named step, with the complete file selected. Stop on any error, warning requiring investigation or uncertain commit.

## Ordered execution ledger

All steps pending. Expected objects are from source, not observed in staging.

|Step|Purpose and expected result|Failure stop and recovery|
|---|---|---|
|0001_initial_schema.sql|pgcrypto, set_updated_at, 12 tables, 14 explicit indexes and 11 update triggers. Adds checks and referential constraints. RLS comes later.|Extension permission, conflicting definitions or FK dependency. Roll back open transaction, compare actual tables, constraints and triggers to baseline. Resolve collisions before any retry.|
|0002_rls_policies.sql|Auth insert sync trigger, five definer functions including four scope helpers, RLS on 12 tables and 23 policies. Auth trigger creation is conditional.|Missing Auth objects, trigger permissions or name collisions. Confirm existing trigger ownership, enabled status, helper signatures and policy definitions. Do not continue if Auth sync was skipped.|
|0003_activity.sql|Private client-documents bucket, 5,000,000 bytes, PDF, DOCX and TXT. Revokes three DML privileges on five tables. Installs invoker approval RPC and grants service execution.|Mismatched bucket or role permissions. Preserve existing bucket, compare settings, RPC signature and grants. No object policies are installed.|
|0004_document_identity.sql|Nullable SHA-256 text check, per-business/client partial unique index and two query indexes. 17 explicit indexes total.|Existing duplicates, drifted column or invalid index. Examine definitions and duplicate counts. Do not delete rows automatically.|
|verify-staging.sql|Read-only. Expect zero discrepancy rows, including presence of the original business insert policy.|Any row or query error stops progress. Compare the named objects against source. This file checks names and selected flags, not full definitions.|
|0005_harden_businesses_rls.sql|Remove businesses_insert_authenticated, revoke INSERT/UPDATE/DELETE for anon and authenticated on four tables, preserve reads. Expect 22 public policies in a clean project.|Check ownership, effective grants and policy list. Do not restore broad privileges. Verify by running database/check-6.2C-after-0005.sql and reviewing every returned row.|

If a statement fails, stop immediately. Roll back only a still-open transaction in that session. A disconnected editor or timeout leaves commit status unknown. Inspect catalogs and compare with the last verified checkpoint. For committed partial changes use a reviewed forward repair, or restore into an isolated project and verify before any cutover. Do not blindly rerun files. IF NOT EXISTS does not validate equivalent definitions. Replaying 0002 after 0005 recreates the removed policy. Original files contain no top-level row purge, truncate or table drop. Trigger and policy replacement, grants, future cascades and the bucket insert still change state.

## Findings and decisions

- **Hold for tenant data design.** Composite client/business references and assignment membership references are present. Documents and commitments reference interactions by id alone. Require same-client and same-business consistency. User references alone do not establish active membership. Ensure ownership invariants, invitation role and portal linkage are checked transactionally. A unique bank identifier prevents duplicates but does not prove correct remote provisioning. Audit bank identity is not constrained to its business's bank.
- **Hold for deletion semantics.** memory_audit and notifications use composite ON DELETE SET NULL with a required business_id. On a referenced client deletion this attempts to clear both columns. Choose a documented restricted/soft-delete policy or, on a compatible PostgreSQL version, clear only client_id. Review the business cascade against audit retention requirements.
- **Hold for explicit permissions.** 0005 is compatible in principle. SupabaseWorkspaceRepository initializes _db with the cached admin client at lines 185-189. Business creation, invitations, membership and assignments use it. Login uses a separate anonymous client. 0005 does not revoke service_role privileges, but it does not grant its table access either. Check effective privileges including inherited and column grants, schema usage and the actual backend role. Workspace and owner inserts are separate requests, as are invitation acceptance updates. Require atomic completion or a documented recovery mechanism.
- **Portal data contract.** FastAPI redacts client responses. RLS filters rows, not individual fields. Browser grants must exclude internal notes and unnecessary workspace and document metadata. 0005 covers only businesses, business_members, business_invitations and client_assignments. clients, users and notifications need an explicit direct-access decision. Do not treat 22 policies as proof of confidentiality. Review definer owners, pinned public search paths, schema CREATE privileges, function execution and the remaining FOR ALL policies.
- **Storage and approval.** Backend upload checks staff scope and uses business/client/random-object paths. No migration installs storage.objects policies. Choose and verify backend-only direct denial with scoped server access, or separately review explicit object policies if direct access is required. Private bucket status alone cannot certify ownership. The approval RPC checks active owner/assigned staff, an extracted document and matching scope before writing an interaction atomically. Check nonblank input, live client status, shared approval semantics and durable retry of subsequent external retention. SHA uniqueness applies only to non-null hashes. Memory audit reads are scoped to owner or assigned employee. No update trigger does not guarantee append-only behavior.
- **Authentication.** ES256 and RS256 paths use project JWKS, authenticated audience and required expiry, subject and audience. Email and UUID subject are checked. No explicit issuer argument. Verify issuer binding, signing-key rotation and logout behavior with synthetic accounts. A cached key and a 300-second JWKS lifetime are distinct. Keep the symmetric secret blank for this asymmetric project. Profile sync assumes email-bearing users and only fires on insert.

## Acceptance before Phase 6.2E

The baseline query ran in SQL Editor with a supplemental compact results query. The post-0005 checker is new and unexecuted. It flags conservative permission differences for manual review. Compare actual FK targets, indexes, trigger bodies, policy predicates, grants and RPC signatures against the exact approved files. A clean checklist alone is insufficient.

Use two synthetic workspaces with owners, assigned and unassigned employees and linked portal clients. Verify FastAPI database access, signup/profile sync, login, issuer/audience, logout and refresh behavior. Confirm expected role-specific datasets, internal field omission, approved sharing, private file access, one approval per document, per-business bank mapping and scoped audit entries. Record expected and observed results without tokens or customer information. Keep Phase 6.2E on hold until all gates have evidence.

References: https://supabase.com/docs/guides/platform/backups and https://supabase.com/docs/guides/api/securing-your-api and https://www.postgresql.org/docs/current/ddl-constraints.html

