# ClientMind AI | Phase 6.2C.2 final database migration acceptance audit

**HOLD — CORRECTIONS REQUIRED**

16 December 2026 · ClientMind-AI-Staging · `pekzbvylferbhtnpaysu` · PostgreSQL 17.12

The intended migration order and the three FastAPI RPC contracts agree. Two acceptance gaps remain. Membership inviter provenance lacks the same tenant constraint used for invitation senders, and the final check cannot certify several required properties of the deployed schema. Neither finding establishes a production incident or a PostgreSQL execution failure.

## Scope and evidence

**NOT RUNTIME VERIFIED** — The prior empty baseline and 75 passed, 0 failed are supplied results. I did not rerun the suite or connect to staging. No local postgres, psql or Docker command was available. Neither Python environment provided pglast or pg_query. No disposable PostgreSQL 17 server or usable local PostgreSQL parser was found. The comparison below uses offline text extraction and source review. It does not compile SQL, resolve catalog types, run triggers or test external services. No SQL was executed, users created, environment or migration files changed, or deployment attempted. PASS means a source-level match.

## Acceptance blockers

**FAIL — Membership inviter integrity.** In `0001_initial_schema.sql`, `business_members.invited_by` references only `public.users(id)` with SET NULL. In `0006_tenant_integrity.sql`, `invitation_sender` covers `business_invitations` only. The acceptance RPC copies a scoped sender correctly, but the membership record itself does not require an inviter from the same business. This is an attribution integrity gap, not evidence of cross-tenant read access. Add a nullable (business_id, invited_by) reference to business_members(business_id, user_id). Define removal semantics explicitly, clearing only invited_by if attribution may be removed. Preserve the null inviter for initial owners. Include this FK in acceptance checks and verify owner creation, invitation acceptance and inviter removal in isolation.

**NEEDS CORRECTION — Final acceptance evidence.** In `check-6.2C-final.sql`, the constraint list primarily checks name and validation. Five FK checks compare local columns and deletion behavior but omit referenced column order. The owner check tests deferral without proving the key mapping. The owner index test accepts any unique partial index of that name. Verify the parent and child key arrays, actions, generated owner/client expressions, original tenant keys and exact owner index relation, key and predicate. Verify trigger timing/events as well as handler identity. Include the new inviter constraint.

**NEEDS CORRECTION — Privilege and baseline checks.** All three checks test browser function access but omit negative service EXECUTE assertions for the five definers and set_updated_at. The final check also omits the two new trigger functions from that negative test. Assert the exact allowed RPC set at each stage, including parameter names and return types for PostgREST. Check effective service column rights beyond UPDATE, especially on notifications. Confirm trusted function ownership and the Auth trigger owner's access to users. The “unexpected application rows” branch checks only Auth and Storage. Add explicit emptiness checks for the 12 tables at final acceptance. The 0006 guard checks them earlier. Require an error-free result and zero findings, never interpret a query error as a pass.

## Execution sequence and recovery

**PASS — Dependency order in the 6.2C.1 correction report.** Use that procedure. The older 6.2C migration runbook and database/schema.sql are explicitly superseded. Paths below are relative to database, with migrations under migrations/.

| Step | File or transaction unit | Required outcome |
|---|---|---|
| 0 | check-6.2C-baseline.sql | Review its summary row, target, roles, existing objects, default grants, Auth and Storage. Confirm recovery point and quiesce writers. |
| 1 | 0001_initial_schema.sql + 0001a_lock_application_tables.sql | One transaction. Create schema objects, revoke default access, pin timestamp helper and enable RLS before commit. |
| 2 | 0002_rls_policies.sql + 0002a_lock_helpers.sql | One transaction. Install Auth hook, helpers and policies, then restrict helper access before commit. |
| 3 | 0003_activity.sql | One transaction. Validate bucket and install initial approval function with restricted execution. |
| 4 | 0004_document_identity.sql | One transaction. Add digest and three indexes. |
| 5 | verify-staging.sql | Read only, zero rows. |
| 6 | 0005_harden_businesses_rls.sql | One transaction. Remove business insert policy and repeat selected revocations. |
| 7 | check-6.2C-after-0005.sql | Read only, zero rows. |
| 8 | 0006_tenant_integrity.sql | One transaction. Enforce empty baseline, replace FKs and install integrity rules before service writes. |
| 9 | 0007_service_operations.sql | One transaction. Apply service ACLs, triggers and RPCs, replacing the old signature. |
| 10 | check-6.2C-final.sql | Read only, zero rows before application traffic. |

**NOT RUNTIME VERIFIED — Atomic execution.** The files do not supply outer transaction wrappers. PL/pgSQL BEGIN blocks do not group migration files. Require one connection and explicit BEGIN/COMMIT per unit above, stopping on errors. Separate auto-commits for either pair could publish defaults before restrictions. Keep Auth, Storage and backend traffic paused through final verification. The intermediate approval grant permits EXECUTE but the invoker lacks table rights until 0007.

**PASS — Recovery plan for this sequence.** Roll back an open failed unit. Preserve earlier commits and record the failed statement and last confirmed checkpoint. After an uncertain commit inspect the catalog and migration history before retrying. A failing read-only checkpoint leaves prior commits intact. Stop, reconcile and repeat that checkpoint. Do not replay 0006 or 0007 blindly because they drop old objects and create named constraints/functions. If a pair committed partially, keep traffic off and reconcile ACLs and object definitions first. Unexpected data invalidates the empty-install procedure. Preserve it and require a reviewed forward repair or approved restore. Never reset managed Auth or Storage as an automatic retry.

## PostgreSQL and relational review

**PASS — PostgreSQL 17 source features.** Stored generated constant role columns, a deferred referencing FK targeting a nondeferrable unique key, column-specific ON DELETE SET NULL, pg_constraint.confdelsetcols and MAINTAIN are consistent with the target major version. The guard accepts 17 and higher, so it does not attest to 17.12. The five dropped legacy names match normal fresh-schema naming. Actual extension installation, DDL rights on auth.users, catalog expressions and role behavior remain unexecuted.

| Status | Relationship | Source assessment |
|---|---|---|
| PASS | Auth, profile and owner | Profile identity restricts Auth deletion. Business creator references a profile. Membership references business and profile. Unique membership and role triples support the deferred owner FK. One owner maximum plus required active creator-owner gives exactly one at commit. |
| PASS | Clients, assignments and invitations | Client creator and assigning member are scoped. Optional portal identity requires the client role. Assignments reference client/business and business/member. Invitations scope sender and target, requiring a client target exactly for client invitations. Membership inviter exception is recorded above. |
| PASS | Interactions, documents and commitments | Child client/business pairs and member references cover creator, uploader, verifier, assignee and approver. Interaction triples prevent mixing clients. Document links restrict interaction deletion. Commitments clear only interaction_id. |
| PASS | Sessions, audit and notifications | Sessions bind member and client. Audit actor, bank and optional client are scoped. Bank and client deletion are restricted for matching audit rows. Notifications keep business and recipient while clearing only client_id. Nullable client keys permit workspace-wide records. |

**NEEDS CORRECTION — Lifecycle expectations.** A verified document requires a verifier, while the original profile FK requests SET NULL on verifier deletion. Such deletion can be refused by the approval check. Auth deletion is already restricted by profile_identity. Document a retention/deprovisioning procedure and test it before promising account deletion. Assignment staff validation runs on assignment writes only. Suspension does not delete assignments, so active membership checks remain necessary and reactivation can restore assignments.

## Service and application contracts

Reviewed backend/app/database/supabase_client.py, api/v1/{auth,businesses,clients,activity}.py and services/hindsight_service.py against the SQL.

**PASS — Static permission mapping.** 0001a clears privileges for PUBLIC, anon, authenticated and service_role on all 12 tables, grants public schema USAGE to service_role and revokes browser/PUBLIC schema CREATE. 0003 and 0005 repeat narrower browser revocations. 0007 grants SELECT and INSERT on all application tables except notifications. UUID generation requires no sequence grants.

| Granted change rights | Matching operations |
|---|---|
| UPDATE users, clients, client_assignments | Profile upserts, client edits, portal binding and assignment upserts |
| UPDATE interactions, documents, commitments | Retention status, approval/linking and commitment changes |
| UPDATE businesses.bank_status, business_members.status, business_invitations.status/accepted_at | Audit trigger, suspension/reactivation and invitation acceptance |
| DELETE client_assignments only | Assignment removal |
| No UPDATE on ai_sessions or memory_audit, no notifications access | Session history and audit insert/read paths fit. No notification operation found. |

**PASS — RLS and function modes.** All 12 tables enable RLS. Membership, role, assignment, portal and shared-item predicates support scoped policies. Direct browser access is closed by grants, including helper EXECUTE. Policies alone cannot restore browser access. FastAPI must enforce business, active membership, assignment and sharing because service_role is expected to bypass RLS. Activity Scope filters business plus client or client row ID. Membership embeds explicitly select the original FK to disambiguate the new reverse owner relationship.

The Auth sync function and four policy helpers are SECURITY DEFINER with qualified relations and an empty final search_path. The timestamp, assignment and bank trigger functions and service RPCs are invokers with an empty path. Trigger invocation does not require granting direct helper execution to API roles. 0007 revokes execution on its five functions from PUBLIC and the three API roles, then grants only the three RPCs to service_role.

| Status | FastAPI call | SQL contract and operational limit |
|---|---|---|
| PASS | create_workspace_with_owner, repository lines 225 onward | Seven named inputs match. Profile upsert tolerates the Auth insert hook. Business insert precedes active owner membership in one RPC. Deferred validation permits this order. SETOF businesses supplies the expected row. Timestamp trigger only changes NEW on updates. |
| PASS | accept_workspace_invitation, repository lines 370 onward | Four named inputs match. Row lock and expiry recheck precede profile and membership writes. Failed portal binding raises and rolls back. accepted_business matches the response lookup. |
| PASS | approve_client_document, activity lines 255–258 | Six named inputs include p_share. The five-input overload is dropped. Staff, client and assignment locks precede the conditional extracted-to-verified change. Interaction and link share the transaction. Empty results map to conflict. |

**NOT RUNTIME VERIFIED — API integration.** Confirm PostgREST schema refresh, named arguments, embedded relationships, service-role row locks with column-specific UPDATE grants, trigger execution and deferred commit behavior on a disposable equivalent. Anonymous signup, password login and reset use Auth, admin logout uses the admin client. Profile operations use service access. Email is required by the profile trigger. Email-less Auth identities are incompatible. Auth signup and workspace creation are separate transactions. Check existing memberships before retrying an unknown workspace result because each attempt generates a fresh UUID.

**PASS — Document contract.** The private client-documents bucket, 5,000,000-byte limit, PDF/DOCX/TXT allowlist, business/client/UUID path and per-client SHA-256 uniqueness match upload construction. Verification requires nonblank bounded text, actor and time. The RPC supplies the interaction link after inserting the note. The CHECK alone does not require that link.

**NOT RUNTIME VERIFIED — Storage.** The scripts check object RLS, absence of object policies and service SELECT/INSERT/DELETE on storage.objects. They do not exercise Storage API authorization, bucket lookup or object removal. Application table revocations do not target storage or auth. Confirm schema access, bucket identity including name, upload and cleanup in a disposable equivalent.

**NEEDS CORRECTION — Partial writes.** Activity upload removes the object on a metadata APIError only. A transport failure or failed removal needs reconciliation by storage path and digest before cleanup. Employee client creation and auto-assignment also use separate requests (repository lines 399–427). If assignment fails the client can persist outside the employee's assigned list. Provide reconciliation or an atomic operation before automatic retries.

**PASS — Bank state transitions.** Workspace creation persists pending and deterministic biz_ plus UUID. The gateway checks the returned bank identity and rejects explicit failure. Audit insert and the AFTER INSERT trigger persist ready or failed together. A later failure cannot downgrade ready. Owner retry reloads the existing business and skips ready. Missing gateway leaves initial provisioning pending and retry returns 503.

**NOT RUNTIME VERIFIED — Bank recovery.** A remote success followed by audit failure can leave the database pending or failed. The wrapper can report failed even if the durable result differs. Concurrent retries may both call acreate_bank. Verify provider behavior for an existing ID, reconcile the remote identity and reread durable state after uncertain outcomes. Do not recreate the workspace to retry provisioning.

## Checkpoint comparison and release criteria

**PASS — Expected inventories.** An offline name-set comparison found no differences for tables, explicit indexes, functions or policies. Trigger totals below follow the timestamp loop and explicit trigger definitions. Implicit constraint indexes and internal FK triggers are excluded.

| Check | Tables | Named indexes | Functions | Policies | Application and Auth triggers |
|---|---:|---:|---:|---:|---:|
| verify-staging.sql | 12 | 17 | 7 | 23 | 12 |
| check-6.2C-after-0005.sql | 12 | 17 | 7 | 22 | 12 |
| check-6.2C-final.sql | 12 | 21 | 11 | 22 | 14 |

The first two checks differ in the expected business insert policy and header. Both correctly expect no service table access and five-argument approval execution. The final check expects the replacement signature, two additional RPCs, two trigger handlers and the staged grant matrix. Inventory agreement cannot prove definitions or execution.

**NOT RUNTIME VERIFIED — Release gate.** Resolve the inviter and verifier gaps, then rehearse the exact transaction units and all checkpoints on an isolated PostgreSQL 17.12 environment with representative managed schemas, roles and grants. Confirm rollback of both paired units, owner validation at commit, invitation and approval concurrency, service writes, document cleanup and bank retry recovery. Record actual outcomes separately from the supplied backend tests. This audit grants no staging execution approval.
