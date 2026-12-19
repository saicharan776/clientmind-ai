-- Forward-only migration after 0012_company_approval_and_activation.sql.
-- Phase 4 & 5 foundation: Multi-admin delegated capabilities, employee specialties, and connection requests.
-- Preserves 0001-0012, historical created_by ownership, and one_owner_per_business.

create table if not exists public.member_access (
  business_id uuid not null references public.company_state(business_id),
  user_id uuid not null,
  base_role text not null check (base_role in ('owner', 'employee', 'client')),
  access_kind text not null check (access_kind in ('admin', 'employee', 'client')),
  job text check (job in ('project_manager', 'developer', 'designer', 'support', 'general')),
  held boolean not null default false,
  version bigint not null default 1,
  primary key (business_id, user_id),
  unique (business_id, user_id, access_kind),
  foreign key (business_id, user_id, base_role)
    references public.business_members (business_id, user_id, role),
  check ((base_role = 'owner' and access_kind = 'admin')
      or (base_role = 'client' and access_kind = 'client')
      or (base_role = 'employee' and access_kind in ('employee', 'admin'))),
  check ((access_kind = 'employee') = (job is not null))
);

create index if not exists idx_member_access_lookup
  on public.member_access (user_id, business_id) where not held;

-- Safe idempotent backfill of existing business_members rows.
insert into public.member_access (business_id, user_id, base_role, access_kind, job, held)
select
  m.business_id,
  m.user_id,
  m.role,
  case when m.role = 'owner' then 'admin' when m.role = 'client' then 'client' else 'employee' end,
  case when m.role = 'employee' then 'general' else null end,
  (m.status <> 'active')
from public.business_members m
join public.company_state cs on cs.business_id = m.business_id
on conflict (business_id, user_id) do nothing;

create table if not exists public.admin_grants (
  business_id uuid not null,
  user_id uuid not null,
  admin_kind text generated always as ('admin'::text) stored,
  capability text not null check (capability in (
    'team', 'clients', 'projects', 'assign', 'review',
    'documents', 'publish', 'reports', 'messages', 'settings', 'ai'
  )),
  granted_by uuid not null references public.users(id),
  granted_at timestamptz not null default now(),
  primary key (business_id, user_id, capability),
  foreign key (business_id, user_id, admin_kind)
    references public.member_access (business_id, user_id, access_kind),
  check (user_id <> granted_by)
);

-- Extend business_invitations safely for optional delegated admin or specialty onboarding.
alter table public.business_invitations
  add column if not exists invited_access_kind text not null default 'standard'
    check (invited_access_kind in ('standard', 'admin')),
  add column if not exists invited_job text
    check (invited_job in ('project_manager', 'developer', 'designer', 'support', 'general')),
  add column if not exists invited_capabilities jsonb not null default '[]'::jsonb;

create table if not exists public.connection_requests (
  id uuid primary key default gen_random_uuid(),
  business_id uuid not null references public.company_state(business_id),
  applicant uuid not null references public.users(id),
  kind text not null check (kind in ('employee', 'client')),
  requested_job text check (requested_job in ('project_manager', 'developer', 'designer', 'support', 'general')),
  message text,
  state text not null default 'pending' check (state in ('pending', 'approved', 'rejected', 'withdrawn')),
  submitted_at timestamptz not null default now(),
  decided_by uuid,
  decided_at timestamptz,
  client_id uuid,
  reason text,
  unique (business_id, id),
  foreign key (business_id, decided_by) references public.member_access (business_id, user_id),
  foreign key (client_id, business_id) references public.clients (id, business_id),
  check ((state = 'approved' and kind = 'client') = (client_id is not null)),
  check ((state in ('approved', 'rejected') and decided_by is not null and decided_at is not null and decided_by <> applicant)
      or (state in ('pending', 'withdrawn') and decided_by is null and decided_at is null))
);

create unique index if not exists idx_connection_requests_one_pending
  on public.connection_requests (business_id, applicant) where state = 'pending';

create index if not exists idx_connection_requests_inbox
  on public.connection_requests (business_id, state, submitted_at, id);

-- Ensure newly inserted business_members rows also create member_access cleanly.
create or replace function public.ensure_member_access_row()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  if exists (select 1 from public.company_state where business_id = new.business_id) then
    insert into public.member_access (business_id, user_id, base_role, access_kind, job, held)
    values (
      new.business_id,
      new.user_id,
      new.role,
      case when new.role = 'owner' then 'admin' when new.role = 'client' then 'client' else 'employee' end,
      case when new.role = 'employee' then 'general' else null end,
      false
    )
    on conflict (business_id, user_id) do nothing;
  end if;
  return new;
end;
$$;

drop trigger if exists trg_ensure_member_access_row on public.business_members;
create trigger trg_ensure_member_access_row
  after insert on public.business_members
  for each row execute function public.ensure_member_access_row();

-- Ensure newly approved companies (where business_members precedes company_state) get member_access rows cleanly.
create or replace function public.sync_member_access_on_company_state()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  insert into public.member_access (business_id, user_id, base_role, access_kind, job, held)
  select
    m.business_id,
    m.user_id,
    m.role,
    case when m.role = 'owner' then 'admin' when m.role = 'client' then 'client' else 'employee' end,
    case when m.role = 'employee' then 'general' else null end,
    (m.status <> 'active')
  from public.business_members m
  where m.business_id = new.business_id
  on conflict (business_id, user_id) do nothing;
  return new;
end;
$$;

drop trigger if exists trg_sync_member_access_on_company_state on public.company_state;
create trigger trg_sync_member_access_on_company_state
  after insert on public.company_state
  for each row execute function public.sync_member_access_on_company_state();

-- Prevent removing or holding the last active non-held Company Admin in a company.
create or replace function public.check_admin_continuity()
returns trigger
language plpgsql
security invoker
set search_path = ''
as $$
declare
  remaining integer;
  target_biz uuid := coalesce(new.business_id, old.business_id);
begin
  if (tg_op = 'DELETE' and old.access_kind = 'admin' and not old.held)
     or (tg_op = 'UPDATE' and old.access_kind = 'admin' and (new.access_kind <> 'admin' or new.held)) then
    select count(*) into remaining
    from public.member_access ma
    join public.business_members bm
      on bm.business_id = ma.business_id and bm.user_id = ma.user_id
    where ma.business_id = target_biz
      and ma.access_kind = 'admin'
      and not ma.held
      and bm.status = 'active';
    if remaining = 0 then
      raise exception 'Company must retain at least one active non-held administrator' using errcode = '23514';
    end if;
  end if;
  return coalesce(new, old);
end;
$$;

drop trigger if exists trg_check_admin_continuity on public.member_access;
create trigger trg_check_admin_continuity
  after update or delete on public.member_access
  for each row execute function public.check_admin_continuity();

-- Update invitation acceptance RPC to populate member_access, job specialty, and admin_grants atomically.
create or replace function public.accept_workspace_invitation(
  p_actor uuid,
  p_email text,
  p_name text,
  p_hash text
)
returns table(accepted_business uuid)
language plpgsql
security invoker
set search_path = ''
as $$
declare
  invitation public.business_invitations;
  cap text;
  access_k text;
begin
  select * into invitation
  from public.business_invitations i
  where i.token_hash = p_hash
    and i.status = 'pending'
    and lower(i.email) = lower(p_email)
    and i.expires_at > now()
  for update;

  if not found or invitation.expires_at <= clock_timestamp() then
    return;
  end if;

  perform 1 from public.company_state
  where business_id = invitation.business_id and state = 'active' for share;
  if not found then
    return;
  end if;

  if exists (
    select 1 from public.business_members
    where business_id = invitation.business_id and user_id = p_actor
  ) then
    return;
  end if;

  insert into public.users (id, email, full_name)
  values (p_actor, lower(p_email), p_name)
  on conflict (id) do update set email = excluded.email, full_name = excluded.full_name;

  insert into public.business_members (business_id, user_id, role, invited_by)
  values (invitation.business_id, p_actor, invitation.role, invitation.invited_by);

  if invitation.role = 'client' then
    update public.clients
    set portal_user_id = p_actor
    where id = invitation.client_id
      and business_id = invitation.business_id
      and deleted_at is null
      and portal_user_id is null;
    if not found then
      raise exception 'Portal link unavailable' using errcode = '23514';
    end if;
    access_k := 'client';
  elsif invitation.invited_access_kind = 'admin' then
    access_k := 'admin';
  else
    access_k := 'employee';
  end if;

  insert into public.member_access (business_id, user_id, base_role, access_kind, job, held)
  values (
    invitation.business_id,
    p_actor,
    invitation.role,
    access_k,
    case when access_k = 'employee' then coalesce(invitation.invited_job, 'general') else null end,
    false
  )
  on conflict (business_id, user_id) do update
    set access_kind = excluded.access_kind,
        job = excluded.job;

  if access_k = 'admin' and invitation.invited_by is not null and invitation.invited_by <> p_actor then
    for cap in select jsonb_array_elements_text(invitation.invited_capabilities) loop
      insert into public.admin_grants (business_id, user_id, capability, granted_by)
      values (invitation.business_id, p_actor, cap, invitation.invited_by)
      on conflict (business_id, user_id, capability) do nothing;
    end loop;
  end if;

  update public.business_invitations
  set status = 'accepted', accepted_at = now()
  where id = invitation.id;

  return query select invitation.business_id;
end;
$$;

-- Strict RLS & least-privilege grants.
alter table public.member_access enable row level security;
alter table public.member_access force row level security;

alter table public.admin_grants enable row level security;
alter table public.admin_grants force row level security;

alter table public.connection_requests enable row level security;
alter table public.connection_requests force row level security;

revoke all on table public.member_access, public.admin_grants, public.connection_requests
  from public, anon, authenticated, service_role;

grant select, insert, update on public.member_access, public.connection_requests to service_role;
grant select, insert, delete on public.admin_grants to service_role;

drop policy if exists member_access_self_read on public.member_access;
create policy member_access_self_read
  on public.member_access
  for select
  to authenticated
  using (user_id = auth.uid());

drop policy if exists admin_grants_self_read on public.admin_grants;
create policy admin_grants_self_read
  on public.admin_grants
  for select
  to authenticated
  using (user_id = auth.uid());

drop policy if exists connection_requests_applicant_read on public.connection_requests;
create policy connection_requests_applicant_read
  on public.connection_requests
  for select
  to authenticated
  using (applicant = auth.uid());

revoke all on function public.ensure_member_access_row(), public.sync_member_access_on_company_state(), public.check_admin_continuity()
  from public, anon, authenticated, service_role;


-- Link a client only after membership exists. All changes roll back together.
create function public.approve_connection(
  p_business uuid, p_request uuid, p_actor uuid, p_client uuid, p_job text, p_reason text, p_trace uuid
) returns setof public.connection_requests
language plpgsql security invoker set search_path = '' as $$
declare
  req public.connection_requests;
begin
  select * into req from public.connection_requests
    where id = p_request and business_id = p_business and state = 'pending'
      and applicant <> p_actor for update;
  if not found then return; end if;
  perform 1 from public.member_access m
    join public.company_state c on c.business_id = m.business_id
    join public.business_members b on b.business_id = m.business_id and b.user_id = m.user_id
    join public.account_state a on a.user_id = m.user_id
    where m.business_id = p_business and m.user_id = p_actor and not m.held
      and m.access_kind = 'admin' and c.state = 'active' and b.status = 'active' and a.state = 'active'
      and (m.base_role = 'owner' or exists (
        select 1 from public.admin_grants where business_id = p_business and user_id = p_actor and capability = 'team'
      ));
  if not found then return; end if;

  insert into public.business_members(business_id,user_id,role,invited_by)
    values (p_business, req.applicant, req.kind, p_actor);
  if req.kind = 'client' then
    update public.clients set portal_user_id = req.applicant
      where business_id = p_business and id = p_client and portal_user_id is null
      and deleted_at is null and status <> 'archived';
    if not found then raise exception 'Client unavailable' using errcode = '23514'; end if;
  else
    update public.member_access set job = coalesce(p_job,req.requested_job,'general')
      where business_id = p_business and user_id = req.applicant;
  end if;
  insert into public.events(business_id,actor,actor_kind,action,object_kind,object_id,trace_id,result)
    values(p_business,p_actor,'user','company.connection_request.approved','connection_request',p_request,p_trace,'allowed');
  return query update public.connection_requests
    set state = 'approved', decided_by = p_actor, decided_at = now(), reason = p_reason,
        client_id = case when req.kind = 'client' then p_client end
    where id = p_request and business_id = p_business returning *;
end;
$$;
revoke all on function public.approve_connection(uuid,uuid,uuid,uuid,text,text,uuid) from public, anon, authenticated;
grant execute on function public.approve_connection(uuid,uuid,uuid,uuid,text,text,uuid) to service_role;
