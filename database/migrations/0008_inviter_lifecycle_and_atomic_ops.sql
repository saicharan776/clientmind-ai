-- After 0007. Empty staging database only. Preserves 0001-0007 unmodified.
-- Resolves Phase 6.2C.2 acceptance findings:
--   1. Membership inviter tenant integrity (nullable business-scoped FK clearing only invited_by).
--   2. Verifier provenance consistency on verified documents.
--   3. Atomic employee client creation and auto-assignment RPC.

alter table public.business_members
  drop constraint if exists business_members_invited_by_fkey,
  add constraint membership_inviter foreign key (business_id, invited_by)
  references public.business_members(business_id, user_id)
  on delete set null (invited_by);

alter table public.documents
  drop constraint if exists documents_verified_by_fkey,
  drop constraint if exists document_verifier,
  add constraint document_verifier foreign key (business_id, verified_by)
  references public.business_members(business_id, user_id)
  on delete restrict;

-- Client creation and optional staff self-assignment execute as one transaction.
create function public.create_client_with_assignment(
 p_id uuid,
 p_business uuid,
 p_actor uuid,
 p_name text,
 p_email text,
 p_phone text,
 p_company text,
 p_industry text,
 p_notes text,
 p_auto_assign boolean default false
) returns setof public.clients
language plpgsql security invoker set search_path = '' as $fn$
declare created public.clients;
begin
 perform 1 from public.business_members m
 where m.business_id = p_business
   and m.user_id = p_actor
   and m.status = 'active'
   and m.role in ('owner', 'employee')
 for share of m;
 if not found then
   raise exception 'Staff membership required' using errcode = '42501';
 end if;

 insert into public.clients(
   id, business_id, name, email, phone, company_name, industry, notes, status, created_by
 )
 values(
   p_id,
   p_business,
   btrim(p_name),
   case when p_email is null then null else lower(p_email) end,
   p_phone,
   p_company,
   p_industry,
   p_notes,
   'active',
   p_actor
 )
 returning * into created;

 if p_auto_assign then
   insert into public.client_assignments(business_id, client_id, user_id, assigned_by)
   values(p_business, p_id, p_actor, p_actor)
   on conflict(client_id, user_id) do nothing;
 end if;

 return next created;
end $fn$;

revoke all on function public.create_client_with_assignment(uuid,uuid,uuid,text,text,text,text,text,text,boolean)
 from public, anon, authenticated, service_role;
grant execute on function public.create_client_with_assignment(uuid,uuid,uuid,text,text,text,text,text,text,boolean)
 to service_role;
