# ClientMind staging verification

## Release decision

Hold production. The isolated free Supabase project ClientMind-QA-Isolated contains synthetic records. The API and frontend ran locally against managed Auth, PostgREST and Storage. No production migration, push, hosting change or purchase occurred.

## Checks completed

- Hosted follow-up on codex/staging. The free Render service at https://clientmind-qa-api.onrender.com/api/v1/health returned staging. A login preflight accepted https://clientmind-ai-git-codex-staging-letmein-76-s-projects.vercel.app and rejected the production frontend origin. Vercel overrides are scoped to this branch.

- Ran the 20-file migration sequence on disposable PostgreSQL. Applied the first 19 files and then 0018 on isolated Supabase. All 40 public tables checked had RLS enabled. Anonymous and signed-in reads returned no accessible rows or were denied on outbox, member_access, project_memory, memory_sync and events.
- Verified application review, CEO MFA, activation and founder setup. A password-only founder grant returned 403. After real Supabase TOTP verification, grant and revocation returned 200. Team-only access returned 403 for clients.
- Exercised project assignment, task submission, approval, completion, publication, client portal redaction, channel restrictions, reporting and private text upload/download. Premature completion and unauthorized client download were denied.
- Raced two submissions, reviews and completions per transition. Each pair produced one 200 and one 409. Migration 0018 couples state changes with audit writes.
- Dispatched real email and project memory jobs individually. Gmail received a notification and invitation. Followed the email link in a browser, set a password, joined as employee, signed out, signed back in and verified the role. Signed out afterward. The temporary Brevo key was deactivated.
- Hindsight recall found the tagged fact after indexing delay. Reflection mentioned violet and the 22nd. Groq returned the expected weekday. These were synthetic samples.
- Full backend run passed 158 tests with six warnings. A subsequent seven-test worker run included one additional simulated queue failure, cancellation and restart test. Frontend passed 35 tests, type checking and production build. Browser smoke covered seven role or account states and 34 guest pages with local fixtures.

## Remaining release checks

1. Verify hosted staging routing, HTTPS invitation redirects, CORS, cookies and environment separation. Exercise the production build against staging for every role. The Gmail test used a local frontend.
2. Verify sustained polling and restart on the intended host with a pending job. Confirm retry exhaustion monitoring and provider quota limits. Workers use expiring leases and bounded retries. A provider can accept a request before a worker loses its lease. Check for duplicate delivery. Daily delivery delays individual messages without grouping them.
3. Rehearse backup restoration and upgrade against a representative existing schema before approved live changes. Verify the deployed migration baseline first. File structure checks do not provide antivirus scanning. High-volume testing and exhaustive permission combinations remain open.
4. Obtain explicit production migration, push and deployment approval. Follow the [migration plan](production-migration-plan.md) and [worker settings](environment-variable-checklist.md).
