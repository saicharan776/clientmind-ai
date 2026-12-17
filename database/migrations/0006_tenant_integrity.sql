-- After 0005. New, still-empty staging database only. PostgreSQL >= 17.
-- Fail on drift rather than replacing unknown objects. No row repair or deletion.
do $guard$
declare t text; occupied boolean;
begin
 if current_setting('server_version_num')::int < 170000 then
   raise exception 'PostgreSQL 17+ required';
 end if;
 foreach t in array array['users', 'businesses', 'business_members', 'clients', 'client_assignments', 'business_invitations', 'interactions', 'documents', 'commitments', 'ai_sessions', 'memory_audit', 'notifications'] loop
   execute format('select exists(select from public.%I)',t) into occupied;
   if occupied then raise exception 'Expected empty application tables'; end if;
 end loop;
 if exists(select from auth.users) or exists(select from storage.objects)
   or exists(select from storage.buckets where id <> 'client-documents')
   or exists(select from pg_policies where schemaname='storage' and tablename='objects')
   or not exists(select from pg_class where oid='storage.objects'::regclass and relrowsecurity)
 then raise exception 'Review Auth and Storage baseline'; end if;
end $guard$;

alter table public.users add constraint profile_identity foreign key(id) references auth.users(id) on delete restrict;
alter table public.businesses
 add column bank_status text not null default 'pending' constraint bank_state check (bank_status in ('pending','ready','failed')),
 add constraint bank_identity check (hindsight_bank_id='biz_'||id::text),
 add constraint business_bank_pair unique(id,hindsight_bank_id);
create unique index one_owner_per_business on public.business_members(business_id) where role='owner';
alter table public.business_members
 add constraint membership_role_key unique(business_id,user_id,role),
 add constraint active_owner check (role <> 'owner' or status='active');
-- Defer until the owner insert in the same transaction. No second owner or ownerless workspace.
alter table public.businesses
 add column owner_role text generated always as ('owner'::text) stored,
 add constraint workspace_owner foreign key (id,created_by,owner_role)
 references public.business_members(business_id,user_id,role) deferrable initially deferred;
alter table public.clients
 add column portal_role text generated always as ('client'::text) stored,
 add constraint portal_member foreign key(business_id,portal_user_id,portal_role)
 references public.business_members(business_id,user_id,role),
 add constraint client_creator foreign key(business_id,created_by) references public.business_members(business_id,user_id);
alter table public.client_assignments
 add constraint assigning_member foreign key(business_id,assigned_by) references public.business_members(business_id,user_id);
alter table public.business_invitations
 add constraint invitation_target check ((role='client')=(client_id is not null)),
 add constraint invitation_sender foreign key(business_id,invited_by) references public.business_members(business_id,user_id);
alter table public.interactions
 add constraint interaction_scope unique(id,business_id,client_id),
 add constraint interaction_creator foreign key(business_id,created_by) references public.business_members(business_id,user_id);
alter table public.documents
 drop constraint documents_interaction_id_fkey,
 add constraint document_interaction foreign key(interaction_id,business_id,client_id)
 references public.interactions(id,business_id,client_id) on delete restrict,
 add constraint document_uploader foreign key(business_id,uploaded_by) references public.business_members(business_id,user_id),
 add constraint document_verifier foreign key(business_id,verified_by) references public.business_members(business_id,user_id),
 add constraint document_approval check (
   (extraction_status='verified' and verified_at is not null and verified_by is not null and
    extracted_text is not null and extracted_text ~ '[^[:space:]]' and length(extracted_text)<=20000)
   or (extraction_status<>'verified' and verified_at is null and verified_by is null and not is_shared_with_client)),
 add constraint document_size check (file_size_bytes<=5000000),
 add constraint document_path check (storage_path ~ ('^'||business_id::text||'/'||client_id::text||
 '/[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}[.]'||file_type||'$')),
 alter column file_sha256 set not null;
alter table public.commitments
 drop constraint commitments_interaction_id_fkey,
 add constraint commitment_interaction foreign key(interaction_id,business_id,client_id)
 references public.interactions(id,business_id,client_id) on delete set null (interaction_id),
 add constraint commitment_creator foreign key(business_id,created_by) references public.business_members(business_id,user_id),
 add constraint commitment_assignee foreign key(business_id,assigned_to) references public.business_members(business_id,user_id),
 add constraint commitment_approver foreign key(business_id,approved_by) references public.business_members(business_id,user_id);
alter table public.ai_sessions add constraint session_member foreign key(business_id,user_id)
 references public.business_members(business_id,user_id);
-- Audit links must survive. Archive clients rather than deleting audit history.
alter table public.memory_audit
 drop constraint memory_audit_client_id_business_id_fkey,
 drop constraint memory_audit_business_id_fkey,
 add constraint audit_client foreign key(client_id,business_id) references public.clients(id,business_id) on delete restrict,
 add constraint audit_bank foreign key(business_id,hindsight_bank_id) references public.businesses(id,hindsight_bank_id) on delete restrict,
 add constraint audit_actor foreign key(business_id,actor_user_id) references public.business_members(business_id,user_id);
alter table public.notifications
 drop constraint notifications_client_id_business_id_fkey,
 add constraint notification_client foreign key(client_id,business_id) references public.clients(id,business_id) on delete set null (client_id),
 add constraint notification_recipient foreign key(business_id,user_id) references public.business_members(business_id,user_id);
create index idx_notification_client on public.notifications(business_id,client_id);
create index idx_document_interaction on public.documents(interaction_id,business_id,client_id);
create index idx_commitment_interaction on public.commitments(interaction_id,business_id,client_id);
