-- Forward-only migration after 0014_projects_milestones_tasks.sql.
-- Phase 7: Audience-separated Channels, Messages, Read Positions, Change Requests, Attachments, Outbox, Notification Sources & Preferences.

create table if not exists public.channels (
  business_id uuid not null,
  project_id uuid not null,
  id uuid not null default gen_random_uuid(),
  audience text not null check (audience in ('internal', 'client')),
  subject text not null check (length(btrim(subject)) between 1 and 200),
  created_at timestamptz not null default now(),
  primary key (business_id, project_id, id),
  foreign key (business_id, project_id) references public.projects (business_id, id),
  unique (business_id, project_id, id, audience)
);

create table if not exists public.messages (
  business_id uuid not null,
  project_id uuid not null,
  channel_id uuid not null,
  audience text not null check (audience in ('internal', 'client')),
  seq bigint generated always as identity,
  author uuid not null,
  body text not null check (length(btrim(body)) between 1 and 16000),
  sent_at timestamptz not null default now(),
  request_key uuid not null,
  primary key (business_id, project_id, channel_id, seq),
  unique (business_id, author, request_key),
  unique (business_id, project_id, channel_id, seq, audience),
  foreign key (business_id, project_id, channel_id, audience)
    references public.channels (business_id, project_id, id, audience),
  foreign key (business_id, author) references public.member_access (business_id, user_id)
);

create index if not exists idx_messages_channel_seq
  on public.messages (business_id, project_id, channel_id, seq desc);

create table if not exists public.read_positions (
  business_id uuid not null,
  project_id uuid not null,
  channel_id uuid not null,
  user_id uuid not null,
  last_seq bigint not null,
  read_at timestamptz not null default now(),
  primary key (business_id, project_id, channel_id, user_id),
  foreign key (business_id, project_id, channel_id, last_seq)
    references public.messages (business_id, project_id, channel_id, seq),
  foreign key (business_id, user_id) references public.member_access (business_id, user_id)
);

create table if not exists public.change_requests (
  business_id uuid not null,
  project_id uuid not null,
  channel_id uuid not null,
  seq bigint not null,
  audience text generated always as ('client'::text) stored,
  kind text not null check (kind in ('requirement', 'change')),
  state text not null default 'received' check (state in ('received', 'triaged', 'accepted', 'declined', 'delivered')),
  resulting_task uuid,
  version bigint not null default 1,
  primary key (business_id, project_id, channel_id, seq),
  foreign key (business_id, project_id, channel_id, seq, audience)
    references public.messages (business_id, project_id, channel_id, seq, audience),
  foreign key (business_id, project_id, resulting_task)
    references public.tasks (business_id, project_id, id)
);

create table if not exists public.attachments (
  business_id uuid not null,
  project_id uuid not null,
  channel_id uuid not null,
  seq bigint not null,
  id uuid not null default gen_random_uuid(),
  object_key text not null unique,
  sha256 text not null check (sha256 ~ '^[0-9a-f]{64}$'),
  file_name text not null,
  bytes integer not null check (bytes between 1 and 5000000),
  media_type text not null check (media_type in ('pdf', 'docx', 'txt')),
  state text not null check (state in ('quarantined', 'clean', 'blocked', 'removed')),
  created_at timestamptz not null default now(),
  primary key (business_id, id),
  foreign key (business_id, project_id, channel_id, seq)
    references public.messages (business_id, project_id, channel_id, seq),
  check (object_key = business_id::text || '/' || project_id::text || '/' || channel_id::text || '/' || id::text)
);

create index if not exists idx_attachments_message
  on public.attachments (business_id, project_id, channel_id, seq);

create table if not exists public.outbox (
  id uuid primary key default gen_random_uuid(),
  event_id bigint not null references public.events (id),
  topic text not null,
  dedupe_key uuid not null,
  state text not null check (state in ('queued', 'leased', 'sent', 'failed', 'cancelled')),
  attempts integer not null default 0 check (attempts >= 0),
  run_after timestamptz not null default now(),
  lease_until timestamptz,
  provider_ref text,
  error_code text,
  unique (topic, dedupe_key),
  check ((state = 'leased') = (lease_until is not null))
);

create index if not exists idx_outbox_due
  on public.outbox (run_after, id) where state = 'queued';

create index if not exists idx_outbox_lease_recovery
  on public.outbox (lease_until, id) where state = 'leased';

create table if not exists public.notification_sources (
  business_id uuid not null,
  recipient uuid not null,
  event_id bigint not null,
  notification_id uuid not null unique,
  primary key (business_id, recipient, event_id),
  foreign key (business_id, event_id) references public.events (business_id, id),
  foreign key (notification_id, business_id, recipient)
    references public.notifications (id, business_id, user_id)
);

create table if not exists public.notification_preferences (
  user_id uuid primary key references public.users (id) on delete cascade,
  email_enabled boolean not null default true,
  in_app_enabled boolean not null default true,
  digest_mode text not null default 'immediate' check (digest_mode in ('immediate', 'daily', 'off')),
  updated_at timestamptz not null default now()
);

-- Strict RLS & least privilege.
alter table public.channels enable row level security;
alter table public.channels force row level security;
alter table public.messages enable row level security;
alter table public.messages force row level security;
alter table public.read_positions enable row level security;
alter table public.read_positions force row level security;
alter table public.change_requests enable row level security;
alter table public.change_requests force row level security;
alter table public.attachments enable row level security;
alter table public.attachments force row level security;
alter table public.outbox enable row level security;
alter table public.outbox force row level security;
alter table public.notification_sources enable row level security;
alter table public.notification_sources force row level security;
alter table public.notification_preferences enable row level security;
alter table public.notification_preferences force row level security;

revoke all on table
  public.channels,
  public.messages,
  public.read_positions,
  public.change_requests,
  public.attachments,
  public.outbox,
  public.notification_sources,
  public.notification_preferences
from public, anon, authenticated, service_role;

grant select, insert on public.channels, public.messages, public.notification_sources to service_role;
grant select, insert, update on public.read_positions, public.change_requests, public.attachments, public.outbox, public.notification_preferences to service_role;
grant select, insert, update on public.notifications to service_role;

drop policy if exists notification_preferences_self_read on public.notification_preferences;
create policy notification_preferences_self_read
  on public.notification_preferences
  for select
  to authenticated
  using (user_id = auth.uid());
