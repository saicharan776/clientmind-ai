# ClientMind AI | Phase 6.2E.2 staging smoke tests

**PASS ? Approved smoke tests completed and staging returned to the expected empty baseline.**

Project pekzbvylferbhtnpaysu ? Run cm171226a7 ? Final checks UTC 2026-12-17T04:31:09.972961+00:00

Initial user-run checks confirmed the staging pooler identity over TLS 1.3. The 12 application tables, Auth users, Auth identities and Storage objects were empty. One private client-documents bucket existed. The final SQL verifier returned zero rows. Results below combine the operator's previous terminal outputs, the pinned local manifest and the final automated checks.

| Stage | Result | Observed evidence |
|---|---|---|
| 1 Auth trigger | PASS | Four confirmed synthetic accounts produced matching profiles. Workspace creation was separate. |
| 2 ES256 | PASS | Owner sign-in and FastAPI profile HTTP 200. JWKS key, signature, issuer, audience and subject checked. Missing authentication and locally simulated expiry rejected. |
| 3 Workspace | PASS | create_workspace_with_owner returned HTTP 201 through FastAPI for each workspace. Each owner saw only their own membership. |
| 4 Service RPCs | PASS | Both accept_workspace_invitation calls succeeded. create_client_with_assignment created A and C with only C assigned. Workspace and approval RPCs passed in stages 3 and 10. |
| 5 Tenant boundaries | PASS | Employee and portal account saw only C. Second owner saw neither client. Restricted requests returned 403. Direct REST returned 401 anonymous and 403 authenticated, both 42501. |
| 6 Upload | PASS | Employee uploaded one private 617-byte PDF for C. Extracted text, metadata and downloaded bytes matched. |
| 7 Backup | PASS | Complete one-object manifest with matching project, bucket and SHA-256. |
| 8 Recovery dry run | PASS | Existing object produced one conflict and zero uploads. Missing-object and cross-project guards tested offline. No live restore. |
| 9 Storage access | PASS | Five browser contexts returned empty lists and HTTP 400 on download. Backend retrieved matching bytes. |
| 10 Approval | PASS | approve_client_document returned HTTP 200. Owner 1 verified the private document and one interaction was linked. Memory delivery marked failed as expected with gateway disabled. Zero memory audit rows. |
| Cleanup | PASS | Exact object removed, 13 rows deleted directly and four memberships cascaded. Four synthetic Auth users removed. Temporary encrypted passwords and synthetic backup removed. |
| Final baseline | PASS | All 12 tables empty, Auth users and identities zero, objects zero, one private client-documents bucket. check-6.2C-final.sql returned zero discrepancies. |

## Limitations and warnings

Stage 3 stopped before its first write due to a local import error. Stage 5B required read-only reconciliation after an outdated count check. A repeat Storage cleanup invocation was blocked by its lock. Subsequent read-only verification confirmed removal. The test guarded against duplicate uploads and automatic deletion. Hindsight was disabled and no bank provisioning was observed. External cloud inventory was not independently inspected. No migration or deployment command was run. The verifier checks schema and policy expectations, not a byte-for-byte migration history comparison.

PDF SHA-256 10274a266d7b19252d418414c718b588a06db9bb85345fe991f1070af5ee8f9a

## Historical IDs retained for audit

- auth_user c8ec1063-953c-4c31-9927-773980c38dbb
- public.users c8ec1063-953c-4c31-9927-773980c38dbb
- businesses 521ad9eb-091e-45ac-ae86-71a0c0bf2e4e
- business_members 7ff07813-95dc-4874-abde-fc31e491f5ea
- auth_user 2b854d79-d256-44e5-a7ee-abe344a00562
- public.users 2b854d79-d256-44e5-a7ee-abe344a00562
- business_invitations f827b28a-dff1-4b77-8a9f-320ed88825fd
- business_members 5ff9a7e1-b6d4-4247-a9a8-f0a8af5d33a1
- clients aee5a015-f437-4b9c-8d8a-47b589374c6d
- clients cd8c6db0-bb8d-47d5-8715-ed37a66b7ffd
- client_assignments e1344141-3049-4000-943d-5dec6ca3aa7f
- auth_user 7c24a95d-e81b-4124-94f6-137f11dc9b50
- public.users 7c24a95d-e81b-4124-94f6-137f11dc9b50
- businesses dda0e407-15d2-428f-a2d7-ba120cbac50a
- business_members 0660b901-a003-4935-8d1e-5a361163b34a
- auth_user 34d32e90-7f5a-4979-93d5-a7d1e625f589
- public.users 34d32e90-7f5a-4979-93d5-a7d1e625f589
- business_invitations f05b32cd-1181-46a2-9229-90f0173c8b9c
- business_members d51621a3-f555-478a-ac52-081abb725be5
- documents 6c759508-4a93-40dd-b83d-a8a4e8af48e8
- storage.objects d7c08034-c886-44c7-ae57-0c788429ec4d
- interactions 95e4e55f-3144-4982-b244-c26d7b13790c

The credential-free cleanup manifest and safety locks remain in the private run folder. The original database dump was outside the cleanup scope. Deployment requires separate authorization.
