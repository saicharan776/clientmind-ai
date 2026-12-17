-- Existing rows stay nullable until their original files are independently hashed.
alter table public.documents add column if not exists file_sha256 text
  check (file_sha256 ~ '^[a-f0-9]{64}$');
create unique index if not exists documents_per_client_sha256
  on public.documents(business_id,client_id,file_sha256)
  where file_sha256 is not null;
create index if not exists idx_ai_sessions_history
  on public.ai_sessions(business_id,client_id,user_id,created_at desc);
create index if not exists idx_commitments_upcoming
  on public.commitments(business_id,client_id,due_date)
  where status in ('pending','in_progress','awaiting_approval','approved');
