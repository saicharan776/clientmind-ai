-- Forward-only migration after 0015_communication_outbox_notifications.sql.
-- Phase 9: Hindsight Sync Tracking (memory_sync) & Audience-Scoped Project Memory (project_memory).

do $$ begin
  if not exists (
    select 1 from pg_constraint
    where conrelid = 'public.businesses'::regclass
      and conname = 'businesses_id_hindsight_bank_id_key'
  ) then
    alter table public.businesses
      add constraint businesses_id_hindsight_bank_id_key unique (id, hindsight_bank_id);
  end if;
end $$;

create table if not exists public.memory_sync (
  business_id uuid not null,
  client_id uuid not null,
  interaction_id uuid not null,
  bank_id text not null,
  state text not null check (state in ('pending', 'indexed', 'failed', 'disabled')),
  remote_reference text,
  checked_at timestamptz,
  primary key (business_id, interaction_id),
  foreign key (interaction_id, business_id, client_id)
    references public.interactions (id, business_id, client_id),
  foreign key (business_id, bank_id)
    references public.businesses (id, hindsight_bank_id),
  check (state <> 'indexed' or (remote_reference is not null and checked_at is not null))
);

create table if not exists public.project_memory (
  business_id uuid not null,
  client_id uuid not null,
  project_id uuid not null,
  interaction_id uuid not null,
  audience text not null check (audience in ('internal', 'client')),
  primary key (business_id, interaction_id),
  foreign key (business_id, client_id, project_id)
    references public.projects (business_id, client_id, id),
  foreign key (interaction_id, business_id, client_id)
    references public.interactions (id, business_id, client_id)
);

create index if not exists idx_project_memory_retrieval
  on public.project_memory (business_id, project_id, audience, interaction_id);

alter table public.memory_sync enable row level security;
alter table public.memory_sync force row level security;
alter table public.project_memory enable row level security;
alter table public.project_memory force row level security;

revoke all on table public.memory_sync, public.project_memory
  from public, anon, authenticated, service_role;

grant select, insert, update on public.memory_sync to service_role;
grant select, insert, delete on public.project_memory to service_role;
