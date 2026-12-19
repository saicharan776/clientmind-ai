-- Forward-only migration after 0013_delegation_and_connections.sql.
-- Phase 6: Projects, Project Staff, Milestones, Tasks/Subtasks, Mandatory Submissions & Reviews, Client Feedback & Task Events.

create table if not exists public.projects (
  business_id uuid not null references public.company_state(business_id),
  id uuid not null default gen_random_uuid(),
  client_id uuid not null,
  title text not null check (length(btrim(title)) between 1 and 200),
  description text,
  state text not null default 'proposed' check (state in ('proposed', 'active', 'rejected', 'closed', 'archived')),
  proposed_by uuid not null,
  decided_by uuid,
  decided_at timestamptz,
  decision_reason text,
  due_at timestamptz,
  published_at timestamptz,
  published_summary text,
  version bigint not null default 1,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  primary key (business_id, id),
  unique (business_id, client_id, id),
  foreign key (client_id, business_id) references public.clients (id, business_id),
  foreign key (business_id, proposed_by) references public.member_access (business_id, user_id),
  foreign key (business_id, decided_by) references public.member_access (business_id, user_id),
  check ((state = 'proposed' and decided_by is null and decided_at is null)
      or (state <> 'proposed' and decided_by is not null and decided_at is not null)),
  check (published_at is null or state in ('active', 'closed'))
);

create index if not exists idx_client_projects
  on public.projects (business_id, client_id, state, due_at, id);

create table if not exists public.project_staff (
  business_id uuid not null,
  project_id uuid not null,
  user_id uuid not null,
  staff_role text not null default 'employee' check (staff_role in ('owner', 'employee')),
  assigned_by uuid not null,
  assigned_at timestamptz not null default now(),
  ended_at timestamptz,
  primary key (business_id, project_id, user_id),
  foreign key (business_id, user_id, staff_role) references public.business_members (business_id, user_id, role),
  foreign key (business_id, project_id) references public.projects (business_id, id),
  foreign key (business_id, user_id) references public.member_access (business_id, user_id),
  foreign key (business_id, assigned_by) references public.member_access (business_id, user_id),
  check (ended_at is null or ended_at >= assigned_at)
);

create index if not exists idx_project_staff_work
  on public.project_staff (business_id, user_id, project_id) where ended_at is null;

create table if not exists public.milestones (
  business_id uuid not null,
  project_id uuid not null,
  id uuid not null default gen_random_uuid(),
  title text not null check (length(btrim(title)) between 1 and 200),
  due_at timestamptz not null,
  published_at timestamptz,
  achieved_at timestamptz,
  primary key (business_id, project_id, id),
  foreign key (business_id, project_id) references public.projects (business_id, id)
);

create index if not exists idx_milestone_deadlines
  on public.milestones (business_id, project_id, due_at, id);

create table if not exists public.tasks (
  business_id uuid not null,
  project_id uuid not null,
  id uuid not null default gen_random_uuid(),
  parent_id uuid,
  milestone_id uuid,
  author uuid not null,
  assignee uuid,
  title text not null check (length(btrim(title)) between 1 and 300),
  description text,
  due_at timestamptz,
  state text not null check (state in (
    'proposed', 'rejected', 'pending', 'assigned', 'in_progress',
    'submitted', 'changes_requested', 'approved', 'completed', 'cancelled'
  )),
  version bigint not null default 1,
  revision integer not null default 0 check (revision >= 0),
  review_outcome text generated always as (
    case
      when state in ('approved', 'completed') then 'approved'
      when state = 'changes_requested' then 'changes_requested'
      else null
    end
  ) stored,
  submitted_revision integer generated always as (
    case
      when state in ('submitted', 'approved', 'completed', 'changes_requested') then revision
      else null
    end
  ) stored,
  publish_on_approval boolean not null default false,
  completed_at timestamptz,
  published_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  primary key (business_id, project_id, id),
  check (parent_id <> id),
  foreign key (business_id, project_id) references public.projects (business_id, id),
  foreign key (business_id, project_id, parent_id) references public.tasks (business_id, project_id, id),
  foreign key (business_id, project_id, milestone_id) references public.milestones (business_id, project_id, id),
  foreign key (business_id, author) references public.member_access (business_id, user_id),
  foreign key (business_id, project_id, assignee) references public.project_staff (business_id, project_id, user_id),
  check (state in ('proposed', 'rejected', 'pending', 'cancelled') or assignee is not null),
  check ((state = 'completed') = (completed_at is not null)),
  check (published_at is null or state in ('approved', 'completed'))
);

create index if not exists idx_task_queue
  on public.tasks (business_id, assignee, state, due_at, id);

create index if not exists idx_task_review_queue
  on public.tasks (business_id, state, project_id, id) where state = 'submitted';

create index if not exists idx_task_children
  on public.tasks (business_id, project_id, parent_id);

create table if not exists public.submissions (
  business_id uuid not null,
  project_id uuid not null,
  task_id uuid not null,
  revision integer not null check (revision > 0),
  submitted_by uuid not null,
  submitted_at timestamptz not null default now(),
  work_summary text not null check (length(btrim(work_summary)) between 1 and 4000),
  deadline_snapshot timestamptz,
  primary key (business_id, project_id, task_id, revision),
  unique (business_id, project_id, task_id, revision, submitted_by),
  foreign key (business_id, project_id, task_id) references public.tasks (business_id, project_id, id),
  foreign key (business_id, project_id, submitted_by) references public.project_staff (business_id, project_id, user_id)
);

create table if not exists public.decisions (
  business_id uuid not null,
  project_id uuid not null,
  task_id uuid not null,
  revision integer not null,
  submitted_by uuid not null,
  reviewer uuid not null,
  reviewed_at timestamptz not null default now(),
  outcome text not null check (outcome in ('approved', 'changes_requested')),
  reason text,
  primary key (business_id, project_id, task_id, revision),
  unique (business_id, project_id, task_id, revision, outcome),
  foreign key (business_id, project_id, task_id, revision, submitted_by)
    references public.submissions (business_id, project_id, task_id, revision, submitted_by),
  foreign key (business_id, reviewer) references public.member_access (business_id, user_id),
  check (reviewer <> submitted_by),
  check (outcome = 'approved' or nullif(btrim(reason), '') is not null)
);

do $$ begin
  if not exists (
    select 1 from pg_constraint
    where conrelid = 'public.tasks'::regclass
      and conname = 'tasks_submitted_revision_fkey'
  ) then
    alter table public.tasks
      add constraint tasks_submitted_revision_fkey
      foreign key (business_id, project_id, id, submitted_revision, assignee)
      references public.submissions (business_id, project_id, task_id, revision, submitted_by)
      deferrable initially deferred;
  end if;

  if not exists (
    select 1 from pg_constraint
    where conrelid = 'public.tasks'::regclass
      and conname = 'tasks_review_outcome_fkey'
  ) then
    alter table public.tasks
      add constraint tasks_review_outcome_fkey
      foreign key (business_id, project_id, id, revision, review_outcome)
      references public.decisions (business_id, project_id, task_id, revision, outcome)
      deferrable initially deferred;
  end if;
end $$;

create table if not exists public.project_documents (
  business_id uuid not null,
  client_id uuid not null,
  project_id uuid not null,
  document_id uuid not null,
  publish_text boolean not null default false,
  publish_original boolean not null default false,
  primary key (business_id, project_id, document_id),
  foreign key (business_id, client_id, project_id) references public.projects (business_id, client_id, id),
  foreign key (document_id, business_id, client_id) references public.documents (id, business_id, client_id)
);

create table if not exists public.feedback (
  business_id uuid not null,
  project_id uuid not null,
  user_id uuid not null,
  client_id uuid not null,
  rating smallint not null check (rating between 1 and 5),
  comment text,
  created_at timestamptz not null default now(),
  primary key (business_id, project_id, user_id),
  foreign key (business_id, client_id, project_id) references public.projects (business_id, client_id, id),
  foreign key (business_id, client_id, user_id) references public.clients (business_id, id, portal_user_id),
  foreign key (business_id, user_id) references public.member_access (business_id, user_id)
);

create table if not exists public.task_events (
  business_id uuid not null,
  project_id uuid not null,
  task_id uuid not null,
  event_id bigint not null,
  version bigint not null,
  state text not null,
  revision integer not null,
  due_at timestamptz,
  assignee uuid,
  is_leaf boolean not null,
  primary key (business_id, project_id, task_id, version),
  unique (event_id),
  foreign key (business_id, event_id) references public.events (business_id, id),
  foreign key (business_id, project_id, task_id) references public.tasks (business_id, project_id, id),
  foreign key (business_id, project_id, assignee) references public.project_staff (business_id, project_id, user_id)
);

-- Only an explicitly opted-in task can become visible upon independent approval.
create function public.apply_task_publication() returns trigger
language plpgsql security invoker set search_path = '' as $$
begin
  if new.state not in ('approved','completed') then
    new.published_at := null;
  elsif new.state = 'approved' and old.state = 'submitted' and new.publish_on_approval then
    if exists (
      select 1 from public.member_access m
      join public.business_members b using (business_id,user_id)
      join public.account_state a using (user_id)
      where m.business_id = new.business_id and m.user_id = new.author
        and m.access_kind = 'admin' and not m.held and b.status = 'active' and a.state = 'active'
        and (m.base_role = 'owner' or exists (
          select 1 from public.admin_grants g where g.business_id = m.business_id
            and g.user_id = m.user_id and g.capability = 'publish'))
    ) then new.published_at := now(); end if;
  end if;
  return new;
end;
$$;
revoke all on function public.apply_task_publication() from public, anon, authenticated;
create trigger task_publication before update of state on public.tasks
  for each row execute function public.apply_task_publication();

-- Subtask cycle guard (prevents indirect cycles like A -> B -> C -> A).
create or replace function public.check_task_no_cycle()
returns trigger
language plpgsql
security invoker
set search_path = ''
as $$
declare
  cursor_id uuid := new.parent_id;
  hops integer := 0;
begin
  while cursor_id is not null loop
    if cursor_id = new.id then
      raise exception 'Subtask hierarchy cycle detected' using errcode = '23514';
    end if;
    hops := hops + 1;
    if hops > 50 then
      raise exception 'Subtask nesting depth limit exceeded' using errcode = '23514';
    end if;
    select t.parent_id into cursor_id
    from public.tasks t
    where t.business_id = new.business_id
      and t.project_id = new.project_id
      and t.id = cursor_id;
  end loop;
  return new;
end;
$$;

drop trigger if exists trg_check_task_no_cycle on public.tasks;
create trigger trg_check_task_no_cycle
  before insert or update of parent_id on public.tasks
  for each row
  when (new.parent_id is not null)
  execute function public.check_task_no_cycle();

-- Strict RLS & least privilege.
alter table public.projects enable row level security;
alter table public.projects force row level security;
alter table public.project_staff enable row level security;
alter table public.project_staff force row level security;
alter table public.milestones enable row level security;
alter table public.milestones force row level security;
alter table public.tasks enable row level security;
alter table public.tasks force row level security;
alter table public.submissions enable row level security;
alter table public.submissions force row level security;
alter table public.decisions enable row level security;
alter table public.decisions force row level security;
alter table public.project_documents enable row level security;
alter table public.project_documents force row level security;
alter table public.feedback enable row level security;
alter table public.feedback force row level security;
alter table public.task_events enable row level security;
alter table public.task_events force row level security;

revoke all on table
  public.projects,
  public.project_staff,
  public.milestones,
  public.tasks,
  public.submissions,
  public.decisions,
  public.project_documents,
  public.feedback,
  public.task_events
from public, anon, authenticated, service_role;

grant select, insert, update on public.projects, public.project_staff, public.milestones, public.tasks to service_role;
grant select, insert on public.submissions, public.decisions, public.task_events, public.feedback to service_role;
grant select, insert, delete on public.project_documents to service_role;

revoke all on function public.check_task_no_cycle() from public, anon, authenticated, service_role;
