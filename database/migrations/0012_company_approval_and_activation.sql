-- Forward-only migration after 0011_platform_ceo_and_audit.sql.
-- Phase 3: Company registration approval queue, company lifecycle state, and activation links.
-- Preserves all existing businesses safely as 'legacy' / 'active'.

create table if not exists public.company_requests (
  id uuid primary key default gen_random_uuid(),
  applicant uuid not null references public.users(id),
  requested_name text not null check (length(btrim(requested_name)) between 2 and 120),
  industry text,
  contact_email text,
  contact_phone text,
  description text,
  request_key uuid not null,
  submitted_at timestamptz not null default now(),
  state text not null default 'pending' check (state in ('pending', 'approved', 'rejected', 'withdrawn')),
  decided_by uuid references public.users(id),
  decided_at timestamptz,
  reason text,
  unique (applicant, request_key),
  unique (id, applicant, state),
  check ((state = 'pending' and decided_by is null and decided_at is null)
      or (state <> 'pending' and decided_by is not null and decided_at is not null)),
  check (state <> 'rejected' or nullif(btrim(reason), '') is not null),
  check (state <> 'withdrawn' or decided_by = applicant),
  check (state not in ('approved', 'rejected') or decided_by <> applicant)
);

create index if not exists idx_company_requests_pending
  on public.company_requests (submitted_at, id) where state = 'pending';

create unique index if not exists idx_company_requests_one_pending_per_applicant
  on public.company_requests (applicant) where state = 'pending';

create table if not exists public.company_state (
  business_id uuid primary key references public.businesses(id),
  origin text not null check (origin in ('legacy', 'approved')),
  request_id uuid unique,
  founding_user uuid not null references public.users(id),
  approval text generated always as ('approved'::text) stored,
  state text not null check (state in ('activation_pending', 'active', 'suspended')),
  version bigint not null default 1,
  changed_at timestamptz not null default now(),
  check ((origin = 'approved') = (request_id is not null)),
  foreign key (request_id, founding_user, approval)
    references public.company_requests (id, applicant, state),
  foreign key (business_id, founding_user)
    references public.business_members (business_id, user_id),
  foreign key (business_id, founding_user)
    references public.businesses (id, created_by)
);

-- Safely backfill pre-existing companies without reclassifying or holding them.
insert into public.company_state (business_id, origin, request_id, founding_user, state)
select b.id, 'legacy', null, b.created_by, 'active'
from public.businesses b
on conflict (business_id) do nothing;

create table if not exists public.activation_links (
  id uuid primary key default gen_random_uuid(),
  business_id uuid not null references public.company_state(business_id),
  digest text not null unique check (digest ~ '^[a-f0-9]{64}$'),
  issued_at timestamptz not null default now(),
  expires_at timestamptz not null,
  closed_at timestamptz,
  outcome text check (outcome in ('accepted', 'revoked', 'expired')),
  check (expires_at > issued_at),
  check ((closed_at is null) = (outcome is null)),
  check (outcome <> 'accepted' or closed_at < expires_at)
);

create unique index if not exists idx_activation_links_current
  on public.activation_links (business_id) where closed_at is null;

-- Revoke service_role access to the legacy unapproved workspace-creation RPC.
revoke all on function public.create_workspace_with_owner(uuid, uuid, text, text, text, text, text)
  from public, anon, authenticated, service_role;

-- Atomic CEO approval RPC: transitions pending application -> creates business + founder + activation_pending state + activation digest.
create or replace function public.approve_company_application(
  p_request_id uuid,
  p_ceo_id uuid,
  p_business_id uuid,
  p_slug text,
  p_digest text,
  p_expires_at timestamptz
)
returns table(business_id uuid, company_state text, already_approved boolean)
language plpgsql
security definer
set search_path = ''
as $$
declare
  req public.company_requests;
  existing_biz uuid;
begin
  if not exists (
    select 1 from public.platform_principal p
    join public.account_state a on a.user_id = p.user_id
    where p.singleton = true and p.user_id = p_ceo_id and a.state = 'active'
  ) then
    raise exception 'Platform CEO authority required' using errcode = '42501';
  end if;

  select * into req from public.company_requests where id = p_request_id for update;
  if not found then
    raise exception 'Application not found' using errcode = 'P0002';
  end if;

  if req.state = 'approved' then
    select cs.business_id into existing_biz from public.company_state cs where cs.request_id = req.id;
    return query select existing_biz, (select cs2.state from public.company_state cs2 where cs2.business_id = existing_biz), true;
    return;
  end if;

  if req.state <> 'pending' then
    raise exception 'Application is already finalized in state %', req.state using errcode = '23514';
  end if;

  if req.applicant = p_ceo_id then
    raise exception 'CEO cannot approve own application' using errcode = '23514';
  end if;

  update public.company_requests
  set state = 'approved',
      decided_by = p_ceo_id,
      decided_at = now(),
      reason = coalesce(reason, 'Approved by Platform CEO')
  where id = req.id;

  insert into public.businesses (id, name, slug, industry, created_by, hindsight_bank_id)
  values (p_business_id, btrim(req.requested_name), p_slug, req.industry, req.applicant, 'biz_' || p_business_id::text);

  insert into public.business_members (business_id, user_id, role, status)
  values (p_business_id, req.applicant, 'owner', 'active');

  insert into public.company_state (business_id, origin, request_id, founding_user, state)
  values (p_business_id, 'approved', req.id, req.applicant, 'activation_pending');

  insert into public.activation_links (business_id, digest, expires_at)
  values (p_business_id, p_digest, p_expires_at);

  return query select p_business_id, 'activation_pending'::text, false;
end;
$$;

-- Atomic founder activation acceptance RPC.
create or replace function public.accept_company_activation(
  p_actor uuid,
  p_digest text
)
returns table(activated_business uuid)
language plpgsql
security definer
set search_path = ''
as $$
declare
  link_row public.activation_links;
  cs_row public.company_state;
begin
  select * into link_row
  from public.activation_links
  where digest = p_digest
    and closed_at is null
  for update;

  if not found then
    return;
  end if;

  if link_row.expires_at <= clock_timestamp() then
    update public.activation_links
    set closed_at = now(), outcome = 'expired'
    where id = link_row.id;
    return;
  end if;

  select * into cs_row
  from public.company_state
  where business_id = link_row.business_id
  for update;

  if not found or cs_row.founding_user <> p_actor or cs_row.state <> 'activation_pending' then
    return;
  end if;

  if exists (
    select 1 from public.account_state where user_id = p_actor and state <> 'active'
  ) then
    return;
  end if;

  update public.activation_links
  set closed_at = now(), outcome = 'accepted'
  where id = link_row.id;

  update public.company_state
  set state = 'active',
      version = version + 1,
      changed_at = now()
  where business_id = cs_row.business_id;

  return query select cs_row.business_id;
end;
$$;

-- Atomic activation reissue (invalidates previous open link cleanly).
create or replace function public.reissue_company_activation(
  p_business_id uuid,
  p_digest text,
  p_expires_at timestamptz
)
returns public.activation_links
language plpgsql
security definer
set search_path = ''
as $$
declare
  new_link public.activation_links;
begin
  perform 1 from public.company_state
  where business_id = p_business_id and state = 'activation_pending'
  for update;
  if not found then
    raise exception 'Company is not in activation_pending state' using errcode = '23514';
  end if;

  update public.activation_links
  set closed_at = now(), outcome = 'revoked'
  where business_id = p_business_id and closed_at is null;

  insert into public.activation_links (business_id, digest, expires_at)
  values (p_business_id, p_digest, p_expires_at)
  returning * into new_link;

  return new_link;
end;
$$;

alter table public.company_requests enable row level security;
alter table public.company_requests force row level security;

alter table public.company_state enable row level security;
alter table public.company_state force row level security;

alter table public.activation_links enable row level security;
alter table public.activation_links force row level security;

revoke all on table public.company_requests, public.company_state, public.activation_links
  from public, anon, authenticated, service_role;

grant select, insert, update on public.company_requests to service_role;
grant select, update on public.company_state, public.activation_links to service_role;

drop policy if exists company_requests_applicant_read on public.company_requests;
create policy company_requests_applicant_read
  on public.company_requests
  for select
  to authenticated
  using (applicant = auth.uid());

drop policy if exists company_state_deny_browser on public.company_state;
create policy company_state_deny_browser
  on public.company_state
  for all
  to anon, authenticated
  using (false)
  with check (false);

drop policy if exists activation_links_deny_browser on public.activation_links;
create policy activation_links_deny_browser
  on public.activation_links
  for all
  to anon, authenticated
  using (false)
  with check (false);

revoke all on function
  public.approve_company_application(uuid, uuid, uuid, text, text, timestamptz),
  public.accept_company_activation(uuid, text),
  public.reissue_company_activation(uuid, text, timestamptz)
  from public, anon, authenticated, service_role;

grant execute on function
  public.approve_company_application(uuid, uuid, uuid, text, text, timestamptz),
  public.accept_company_activation(uuid, text),
  public.reissue_company_activation(uuid, text, timestamptz)
  to service_role;
