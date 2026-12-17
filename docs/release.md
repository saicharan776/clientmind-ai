# Staging and deployment

Use a separate Supabase staging project and synthetic records. Take a database backup before updating an existing instance. Apply 0001, 0002, 0003 and 0004 from database/migrations in sequence in the Supabase SQL editor. Migration 0003 requires Supabase Storage and creates the private client-documents bucket. Verify that an existing bucket with this name is private and has no public policies. The migration restricts direct browser writes to activity tables. Review any other applications relying on those grants before rollout.

## FastAPI

Build the backend folder with Docker using docker build -t clientmind-api backend from the repository root. Run behind HTTPS with the environment variables from backend/.env.example injected by the hosting provider. Use APP_ENV=production, PORT=8000 or the platform port, and CORS_ORIGINS set to the exact frontend origin without a trailing slash. Set the proxy request limit to 6 MB for multipart uploads. Keep the service role, JWT secret, Hindsight and Groq keys on the server. Configure the model with GROQ_MODEL. The application expects Supabase JWT settings compatible with backend/app/core/security.py.

Probe /api/v1/health for liveness. /api/v1/health/ready checks configuration only. Confirm actual connectivity with a test account. Review logs for delivery errors and pending interactions before retrying. A process interruption between database commit and delivery can leave a pending record. Reconcile with the Hindsight audit before replaying to avoid duplicate facts.

## Next.js

Import frontend as the Vercel project root. Choose Next.js, npm ci, npm run build and default output. Set NEXT_PUBLIC_API_BASE_URL to the HTTPS API URL including /api/v1, plus the public Supabase URL and anonymous key from frontend/.env.example. Rebuild when these values change. Match the staging origin in CORS and configure approved Supabase auth redirects. Keep preview deployments private until acceptance.

## Acceptance checks

1. Register two test businesses. Create a client and assign one employee. Verify that another employee sees no records until assigned. Suspend and restore the test membership and verify the change on the next request.
2. Record a dated preference, then a newer correction. Check both source IDs in the timeline, the audit entries and the reflection. Verify that a portal account only sees records explicitly shared with it.
3. Upload a synthetic PDF, DOCX and TXT. Check private storage, review extracted text, edit a fact and approve once. Confirm only the edited version reaches memory. Images without text require manual transcription.
4. Add a follow-up, check its due date, generate a draft and compare the cited facts with the originals. Reload to check history. Mark the task complete. Never send test drafts to customers.
5. Verify the app at phone and desktop widths. Check session expiry, recovery, API errors and failed delivery. Run backend pytest and frontend typecheck/build before promotion.

Roll back application images and frontend deployment to the last verified versions if smoke checks fail. Keep source records and audit history intact. Restore database changes only through a separately reviewed recovery procedure.

## Current limits

Activity pages contain at most 50 records per collection. Summary counts reflect all visible records for the selected client. Suggestions use keyword matching. Corrections append dated history. Drafts persist as individual exchanges. Follow-ups use up to five previous exchanges for the same client and user. PDF and DOCX processing is synchronous in the API worker and should be isolated with resource limits before opening uploads to untrusted traffic. There is no automatic background delivery worker or outbound messaging.
