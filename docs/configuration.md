# ClientMind staging checklist

Use separate staging accounts and synthetic records. Keep real values in ignored environment files or the deployment secret manager. Never include their contents in tickets, source control, browser logs, screenshots or test reports.

## Backend

Create backend/.env from backend/.env.example. Run commands from backend. Restart FastAPI after changes.

| Variable | What to configure |
|---|---|
| APP_NAME, APP_VERSION | Service label and deployed release version |
| APP_ENV | staging during verification, production only after acceptance |
| API_V1_PREFIX | /api/v1, matching the public API URL |
| LOG_LEVEL | INFO or WARNING. Avoid verbose provider logging |
| CORS_ORIGINS | Exact frontend origins including scheme and port, comma separated |
| SUPABASE_URL | Staging project HTTPS endpoint |
| SUPABASE_ANON_KEY | Staging publishable key (sb_publishable_) or legacy anon key |
| SUPABASE_SERVICE_ROLE_KEY | Server-only secret key (sb_secret_) or legacy service_role key for database and private storage |
| SUPABASE_JWT_SECRET | Server-only for HS256. Leave empty for asymmetric JWKS verification |
| HINDSIGHT_BASE_URL | HTTPS endpoint for the staging Hindsight account |
| HINDSIGHT_API_KEY | Server-only staging key |
| GROQ_API_KEY | Server-only staging key |
| GROQ_MODEL | openai/gpt-oss-20b by default. Verify account access before release |
| PORT | Container port, defaults to 8000 |

## Frontend

Create frontend/.env.local from frontend/.env.example. Rebuild Next.js after changes.

| Variable | What to configure |
|---|---|
| NEXT_PUBLIC_API_BASE_URL | Backend HTTPS origin plus /api/v1, no trailing slash |
| NEXT_PUBLIC_SUPABASE_URL | Same project URL as backend |
| NEXT_PUBLIC_SUPABASE_ANON_KEY | Same publishable or legacy anon key, never a secret or service role |

## Database and verification

- Provide an approved staging PostgreSQL connection via a local PostgreSQL service profile and password file outside the project. The web application does not consume a database password.
- Confirm target project and current migration history. Use pg_dump in custom format, validate with pg_restore --list and restore into an isolated compatible test project. Include a separate copy of existing storage objects. Keep backups outside the repository.
- Review differences against staging before applying pending migrations in order. 0001 creates tables, indexes and timestamp triggers. 0002 creates auth synchronization and replaces access policies. 0003 provisions private storage, changes grants and installs the document approval transaction. 0004 adds a nullable file digest, per-client uniqueness and history indexes. Older uploads require a separate hash backfill.
- Validate the private bucket settings and RLS using distinct owner, assigned employee, unassigned employee and portal accounts. Confirm actual read and write behavior via both the API and database roles.
- Verify /api/v1/health and /api/v1/health/ready, then register a synthetic business and verify provisioning, retain, recall, corrections, reflect, document approval, retry and grounded Groq follow-ups. Readiness reports configuration only.
- Keep production deployment blocked until backup recovery, hosted browser checks and all integrations pass. Never use the offline browser build for deployment.

## Local staging entry

Use Supabase Dashboard > Connect for the project URL and Settings > API Keys for the publishable and secret keys. Set SUPABASE_ANON_KEY to the publishable key and SUPABASE_SERVICE_ROLE_KEY to the private secret. These are the names used by this repository. The JWT signing secret is separate and can stay blank for asymmetric signing.

Create dedicated staging keys through https://ui.hindsight.vectorize.io/ and https://console.groq.com/keys. Enter them only in backend/.env. The default Hindsight endpoint is https://api.hindsight.vectorize.io without a version suffix. Each business retains its own biz_{business_id} bank.

From the project root, run backend\.venv\Scripts\python.exe backend\staging_config.py --sync-public after saving the backend file. This fills empty public Supabase fields for hosted supabase.co projects. It checks local format and equality only. It never copies the service key or contacts a provider. Custom domains need manual configuration. Restart both services after editing and rebuild the frontend before hosting.
