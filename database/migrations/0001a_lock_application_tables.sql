-- Same transaction as 0001, before its COMMIT. Fresh installation only.
-- Neutralize broad creation defaults locally without changing other projects or schemas.
revoke all privileges on table
 public.users,
 public.businesses,
 public.business_members,
 public.clients,
 public.client_assignments,
 public.business_invitations,
 public.interactions,
 public.documents,
 public.commitments,
 public.ai_sessions,
 public.memory_audit,
 public.notifications
 from public, anon, authenticated, service_role;
grant usage on schema public to service_role;
revoke create on schema public from public, anon, authenticated;
revoke all on function public.set_updated_at() from public, anon, authenticated, service_role;
alter function public.set_updated_at() set search_path = '';
do $guard$
declare t text;
begin
 foreach t in array array['users', 'businesses', 'business_members', 'clients', 'client_assignments', 'business_invitations', 'interactions', 'documents', 'commitments', 'ai_sessions', 'memory_audit', 'notifications'] loop
   execute format('alter table public.%I enable row level security', t);
 end loop;
end $guard$;
