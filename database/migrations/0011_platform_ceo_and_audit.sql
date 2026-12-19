-- Forward-only migration after 0010_supabase_memory.sql.
-- Phase 2: Singleton Platform CEO identity, global account state, and immutable audit events.
-- Safe for both fresh baselines and populated staging/production databases.

-- Supporting composite unique constraints referenced by later multi-tenant tables.
do $$
begin
  if not exists (
    select 1 from pg_constraint
    where conrelid = 'public.businesses'::regclass
      and conname = 'businesses_id_created_by_key'
  ) then
    alter table public.businesses
      add constraint businesses_id_created_by_key unique (id, created_by);
  end if;

  if not exists (
    select 1 from pg_constraint
    where conrelid = 'public.clients'::regclass
      and conname = 'clients_business_id_id_portal_user_id_key'
  ) then
    alter table public.clients
      add constraint clients_business_id_id_portal_user_id_key unique (business_id, id, portal_user_id);
  end if;

  if not exists (
    select 1 from pg_constraint
    where conrelid = 'public.documents'::regclass
      and conname = 'documents_id_business_id_client_id_key'
  ) then
    alter table public.documents
      add constraint documents_id_business_id_client_id_key unique (id, business_id, client_id);
  end if;

  if not exists (
    select 1 from pg_constraint
    where conrelid = 'public.notifications'::regclass
      and conname = 'notifications_id_business_id_user_id_key'
  ) then
    alter table public.notifications
      add constraint notifications_id_business_id_user_id_key unique (id, business_id, user_id);
  end if;
end $$;

-- Singleton Platform CEO binding. Exactly one row may exist in the entire system.
create table if not exists public.platform_principal (
  singleton boolean primary key default true check (singleton),
  user_id uuid not null unique references public.users(id),
  bound_at timestamptz not null default now(),
  bound_by text not null default 'operator_cli',
  version bigint not null default 1
);

-- Global account lifecycle state separated from tenant memberships.
create table if not exists public.account_state (
  user_id uuid primary key references public.users(id) on delete cascade,
  state text not null default 'active' check (state in ('active', 'suspended')),
  token_valid_after timestamptz,
  reason text,
  version bigint not null default 1,
  changed_by uuid references public.users(id),
  changed_at timestamptz not null default now()
);

-- Backfill existing user identities safely as active without replacing existing rows.
insert into public.account_state (user_id, state)
select u.id, 'active'
from public.users u
on conflict (user_id) do nothing;

-- Append-only platform & tenant audit log.
create table if not exists public.events (
  id bigint generated always as identity primary key,
  occurred_at timestamptz not null default clock_timestamp(),
  business_id uuid references public.businesses(id),
  actor uuid references public.users(id),
  actor_kind text not null check (actor_kind in ('user', 'ceo', 'system', 'anonymous')),
  action text not null check (length(btrim(action)) between 1 and 120),
  object_kind text not null check (length(btrim(object_kind)) between 1 and 80),
  object_id uuid,
  trace_id uuid not null,
  result text not null check (result in ('allowed', 'denied', 'failed')),
  reason_code text,
  metadata jsonb not null default '{}'::jsonb,
  check ((actor_kind in ('user', 'ceo')) = (actor is not null)),
  unique (business_id, id)
);

create index if not exists idx_events_tenant_audit
  on public.events (business_id, occurred_at desc, id desc);

create index if not exists idx_events_actor_audit
  on public.events (actor, occurred_at desc);

create index if not exists idx_events_platform_timeline
  on public.events (occurred_at desc, id desc);

-- Automatically create active account_state when new public.users rows appear.
create or replace function public.ensure_user_account_state()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  insert into public.account_state (user_id, state)
  values (new.id, 'active')
  on conflict (user_id) do nothing;
  return new;
end;
$$;

drop trigger if exists trg_ensure_user_account_state on public.users;
create trigger trg_ensure_user_account_state
  after insert on public.users
  for each row execute function public.ensure_user_account_state();

-- Operator-only out-of-band CEO binding helper (never exposed to browser roles).
create or replace function public.bind_platform_ceo(
  p_user_id uuid,
  p_bound_by text default 'operator_cli',
  p_rotate boolean default false
)
returns public.platform_principal
language plpgsql
security invoker
set search_path = ''
as $$
declare
  bound_row public.platform_principal;
  existing_user uuid;
begin
  if not exists (select 1 from public.users where id = p_user_id) then
    raise exception 'Target user does not exist in public.users' using errcode = '23503';
  end if;

  if exists (select 1 from public.account_state where user_id = p_user_id and state <> 'active') then
    raise exception 'Suspended account cannot be bound as Platform CEO' using errcode = '23514';
  end if;

  select user_id into existing_user from public.platform_principal where singleton = true for update;

  if existing_user is null then
    insert into public.platform_principal (singleton, user_id, bound_by)
    values (true, p_user_id, coalesce(nullif(btrim(p_bound_by), ''), 'operator_cli'))
    returning * into bound_row;
  elsif existing_user = p_user_id then
    select * into bound_row from public.platform_principal where singleton = true;
  elsif p_rotate then
    update public.platform_principal
    set user_id = p_user_id,
        bound_at = now(),
        bound_by = coalesce(nullif(btrim(p_bound_by), ''), 'operator_cli'),
        version = version + 1
    where singleton = true
    returning * into bound_row;
  else
    raise exception 'Platform CEO singleton is already bound' using errcode = '23505';
  end if;

  return bound_row;
end;
$$;

-- Strict RLS & least-privilege grants.
alter table public.platform_principal enable row level security;
alter table public.platform_principal force row level security;

alter table public.account_state enable row level security;
alter table public.account_state force row level security;

alter table public.events enable row level security;
alter table public.events force row level security;

revoke all on table public.platform_principal, public.account_state, public.events
  from public, anon, authenticated, service_role;

revoke all on sequence public.events_id_seq
  from public, anon, authenticated, service_role;

-- Service role receives read access on platform_principal (no direct HTTP insert/update),
-- read/write on account_state, and append-only read/insert on events.
grant select on public.platform_principal to service_role;
grant select, insert, update on public.account_state to service_role;
grant select, insert on public.events to service_role;
grant usage on sequence public.events_id_seq to service_role;

-- Browser roles cannot read or mutate these tables directly.
drop policy if exists platform_principal_deny_all on public.platform_principal;
create policy platform_principal_deny_all
  on public.platform_principal
  for all
  to anon, authenticated
  using (false)
  with check (false);

drop policy if exists account_state_self_read on public.account_state;
create policy account_state_self_read
  on public.account_state
  for select
  to authenticated
  using (user_id = auth.uid());

drop policy if exists events_deny_browser on public.events;
create policy events_deny_browser
  on public.events
  for all
  to anon, authenticated
  using (false)
  with check (false);

revoke all on function public.ensure_user_account_state(), public.bind_platform_ceo(uuid, text, boolean)
  from public, anon, authenticated, service_role;
