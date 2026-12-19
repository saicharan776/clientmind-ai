"""Disposable PostgreSQL 17 rehearsal validating all migrations 0001 through 0018 + runtime negative checks."""
from pathlib import Path
import os
import secrets
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BIN = Path(os.environ.get("PG17_BIN", r"C:\Program Files\PostgreSQL\17\bin"))
MIGRATIONS_DIR = ROOT / "database" / "migrations"

ORDERED_MIGRATIONS = [
    "0001_initial_schema.sql",
    "0001a_lock_application_tables.sql",
    "0002_rls_policies.sql",
    "0002a_lock_helpers.sql",
    "0003_activity.sql",
    "0004_document_identity.sql",
    "0005_harden_businesses_rls.sql",
    "0006_tenant_integrity.sql",
    "0007_service_operations.sql",
    "0008_inviter_lifecycle_and_atomic_ops.sql",
    "0009_workspace_display_fields.sql",
    "0010_supabase_memory.sql",
    "0011_platform_ceo_and_audit.sql",
    "0012_company_approval_and_activation.sql",
    "0013_delegation_and_connections.sql",
    "0014_projects_milestones_tasks.sql",
    "0015_communication_outbox_notifications.sql",
    "0016_project_memory_sync.sql",
    "0017_delivery.sql",
    "0018_atomic_workflows.sql",
]

STUB = """
create role anon;
create role authenticated;
create role service_role bypassrls;
create schema auth;
create table auth.users(id uuid primary key, email text, raw_user_meta_data jsonb);
create function auth.uid() returns uuid language sql stable as $$ select null::uuid $$;
create schema storage;
create table storage.objects(id uuid primary key, bucket_id text, name text, owner uuid, metadata jsonb);
alter table storage.objects enable row level security;
create table storage.buckets(id text primary key, name text, public boolean, file_size_limit bigint, allowed_mime_types text[]);
grant usage on schema storage to service_role;
grant select, insert, delete on storage.objects to service_role;
"""

RUNTIME_TESTS = """
create or replace function pg_temp.must_fail(sql text, expected text) returns void language plpgsql as $$
declare got text;
begin
  execute sql;
  raise exception 'Expected SQLSTATE % to fail, but succeeded: %', expected, sql;
exception when others then
  get stacked diagnostics got = returned_sqlstate;
  if got <> expected then
    raise exception 'Expected SQLSTATE %, got % (%): %', expected, got, sqlerrm, sql;
  end if;
end;
$$;

do $$
declare
  u_ceo uuid := '11111111-1111-1111-1111-111111111111';
  u_ceo2 uuid := '11111111-1111-1111-1111-111111111112';
  u_founder uuid := '22222222-2222-2222-2222-222222222222';
  u_emp uuid := '33333333-3333-3333-3333-333333333333';
  u_cli uuid := '44444444-4444-4444-4444-444444444444';
  req_id uuid := 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa';
  biz_id uuid;
  c_id uuid := 'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb';
  p_id uuid := 'cccccccc-cccc-cccc-cccc-cccccccccccc';
  t1 uuid := 'dddddddd-dddd-dddd-dddd-dddddddddddd';
  t2 uuid := 'eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee';
  ch_int uuid := 'f1111111-1111-1111-1111-111111111111';
  job jsonb; ev bigint;
  digest text := repeat('a', 64);
begin
  insert into auth.users(id, email, raw_user_meta_data) values
    (u_ceo, 'ceo@example.com', '{"full_name":"CEO"}'),
    (u_ceo2, 'ceo2@example.com', '{"full_name":"CEO2"}'),
    (u_founder, 'founder@example.com', '{"full_name":"Founder"}'),
    (u_emp, 'emp@example.com', '{"full_name":"Employee"}'),
    (u_cli, 'cli@example.com', '{"full_name":"Client"}');

  insert into public.users(id, email, full_name) values
    (u_ceo, 'ceo@example.com', 'CEO'),
    (u_ceo2, 'ceo2@example.com', 'CEO2'),
    (u_founder, 'founder@example.com', 'Founder'),
    (u_emp, 'emp@example.com', 'Employee'),
    (u_cli, 'cli@example.com', 'Client')
  on conflict (id) do update set email = excluded.email, full_name = excluded.full_name;

  -- 1. Singleton CEO binding
  perform public.bind_platform_ceo(u_ceo, 'pg17_test', false);
  perform pg_temp.must_fail(
    format('select public.bind_platform_ceo(%L::uuid, ''x'', false)', u_ceo2),
    '23505'
  );

  set local role service_role;
  if has_function_privilege(current_user, 'public.bind_platform_ceo(uuid,text,boolean)', 'EXECUTE')
    then raise exception 'backend may not provision CEO'; end if;
  -- 2. Company approval & activation RPC
  insert into public.company_requests(id, applicant, requested_name, request_key)
  values (req_id, u_founder, 'PG17 Co', gen_random_uuid());

  biz_id := gen_random_uuid();
  select r.business_id into biz_id
  from public.approve_company_application(req_id, u_ceo, biz_id, 'pg17-co-1', digest, now() + interval '1 day') as r;
  if biz_id is null then raise exception 'Expected approved business UUID'; end if;

  -- Replaying approval returns idempotent row & activation succeeds cleanly
  if exists (
    select 1 from public.accept_company_activation(u_emp, digest)
  ) then raise exception 'Wrong actor accepted activation'; end if;

  if not exists (
    select 1 from public.accept_company_activation(u_founder, digest)
  ) then raise exception 'Founder failed activation'; end if;

  -- Replay activation rejected
  if exists (
    select 1 from public.accept_company_activation(u_founder, digest)
  ) then raise exception 'Replayed activation should not succeed'; end if;

  -- 3. Continuity protection: cannot hold or demote sole active admin
  perform pg_temp.must_fail(
    format('update public.member_access set held = true where business_id = %L and user_id = %L', biz_id, u_founder),
    '23514'
  );

  -- Enroll employee & test non-admin grant (23503) + founder self-grant (23514)
  insert into public.business_invitations(business_id, email, role, invited_by, token_hash, expires_at)
  values (biz_id, 'emp@example.com', 'employee', u_founder, digest, now() + interval '1 day');
  if not exists (select 1 from public.accept_workspace_invitation(u_emp, 'emp@example.com', 'Employee', digest))
    then raise exception 'employee join failed'; end if;
  perform pg_temp.must_fail(
    format('insert into public.admin_grants(business_id, user_id, capability, granted_by) values (%L, %L, ''team'', %L)', biz_id, u_emp, u_founder),
    '23503'
  );
  perform pg_temp.must_fail(
    format('insert into public.admin_grants(business_id, user_id, capability, granted_by) values (%L, %L, ''team'', %L)', biz_id, u_founder, u_founder),
    '23514'
  );

  -- 4. Client, Project, Subtask Cycle Prevention & Mandatory Review FKs
  insert into public.clients(id, business_id, name, created_by)
  values (c_id, biz_id, 'Acme Client', u_founder);
  insert into public.connection_requests(id,business_id,applicant,kind)
  values(req_id,biz_id,u_cli,'client');
  perform pg_temp.must_fail(
    format('select public.approve_connection(%L,%L,%L,gen_random_uuid(),null,null,gen_random_uuid())',biz_id,req_id,u_founder),
    '23514');
  if exists(select 1 from public.business_members where user_id=u_cli) then raise exception 'partial link'; end if;
  perform public.approve_connection(biz_id,req_id,u_founder,c_id,null,null,gen_random_uuid());
  if not exists(select 1 from public.clients where id=c_id and portal_user_id=u_cli) then raise exception 'portal link failed'; end if;
  if exists(select 1 from public.approve_connection(biz_id,req_id,u_founder,c_id,null,null,gen_random_uuid()))
    then raise exception 'connection replay'; end if;
  insert into public.notifications(business_id,user_id,type,title,body)
  values(biz_id,u_cli,'info','New project message','Open inbox');

  insert into public.projects(business_id, id, client_id, title, state, proposed_by, decided_by, decided_at)
  values (biz_id, p_id, c_id, 'PG17 Project', 'active', u_founder, u_founder, now());
  insert into public.project_staff(business_id, project_id, user_id, staff_role, assigned_by)
  values (biz_id, p_id, u_emp, 'employee', u_founder);

  insert into public.tasks(business_id, project_id, id, author, assignee, title, state)
  values (biz_id, p_id, t1, u_founder, u_emp, 'Parent', 'assigned');
  insert into public.tasks(business_id, project_id, id, parent_id, author, assignee, title, state)
  values (biz_id, p_id, t2, t1, u_founder, u_emp, 'Child', 'assigned');

  -- Indirect cycle T1 -> T2 -> T1 must fail with 23514
  perform pg_temp.must_fail(
    format('update public.tasks set parent_id = %L where business_id = %L and project_id = %L and id = %L', t2, biz_id, p_id, t1),
    '23514'
  );

  -- Force deferred FKs to run before the disposable transaction rolls back.
  set constraints all immediate;
  insert into public.submissions(business_id,project_id,task_id,revision,submitted_by,work_summary)
    values(biz_id,p_id,t2,1,u_emp,'Ready for review');
  update public.tasks set state='submitted',revision=1,publish_on_approval=true where id=t2;
  if exists(select 1 from public.tasks where id=t2 and published_at is not null) then raise exception 'published before approval'; end if;
  perform pg_temp.must_fail(format('update public.tasks set state=''completed'',completed_at=now() where id=%L',t2),'23503');
  perform pg_temp.must_fail(format('insert into public.decisions(business_id,project_id,task_id,revision,submitted_by,reviewer,outcome) values(%L,%L,%L,1,%L,%L,''approved'')',biz_id,p_id,t2,u_emp,u_emp),'23514');
  insert into public.decisions(business_id,project_id,task_id,revision,submitted_by,reviewer,outcome)
    values(biz_id,p_id,t2,1,u_emp,u_founder,'approved');
  update public.tasks set state='approved' where id=t2;
  update public.tasks set state='completed',completed_at=now() where id=t2;

  if not exists(select 1 from public.tasks where id=t2 and published_at is not null) then raise exception 'publication missing'; end if;
  -- 5. Internal channel cannot host change_requests
  insert into public.channels(business_id, project_id, id, audience, subject)
  values (biz_id, p_id, ch_int, 'internal', 'Internal');
  insert into public.messages(business_id, project_id, channel_id, audience, author, body, request_key)
  values (biz_id, p_id, ch_int, 'internal', u_founder, 'Secret internal msg', gen_random_uuid());
  perform pg_temp.must_fail(
    format('insert into public.change_requests(business_id, project_id, channel_id, seq, kind) values (%L, %L, %L, 1, ''change'')', biz_id, p_id, ch_int),
    '23503'
  );

  insert into public.client_assignments(business_id,client_id,user_id,assigned_by) values(biz_id,c_id,u_emp,u_founder);
  insert into public.events(business_id,actor_kind,actor,action,object_kind,object_id,trace_id,result)
    values(biz_id,'user',u_founder,'company.message.sent','channel',ch_int,gen_random_uuid(),'allowed') returning id into ev;
  insert into public.outbox(event_id,topic,dedupe_key,state,recipient)
    values(ev,'message_email',gen_random_uuid(),'queued',u_emp);
  job:=public.claim_delivery('message_email');
  if job->>'email' is distinct from 'emp@example.com' or public.claim_delivery('message_email') is not null then raise exception 'bad email claim'; end if;
  if public.finish_delivery((job->>'id')::uuid,gen_random_uuid(),'fake') then raise exception 'lease bypass'; end if;
  if not public.finish_delivery((job->>'id')::uuid,(job->>'lease')::uuid,null) then raise exception 'retry failed'; end if;
  update public.outbox set run_after=now() where id=(job->>'id')::uuid;
  update public.member_access set held=true where user_id=u_emp;
  if public.claim_delivery('message_email')->>'skipped' is distinct from 'true' then raise exception 'held email'; end if;
  insert into public.interactions(id,business_id,client_id,created_by,source_type,content)
    values(req_id,biz_id,c_id,u_founder,'manual','Synthetic memory');
  insert into public.project_memory values(biz_id,c_id,p_id,req_id,'internal');
  job:=public.claim_delivery('project_memory');
  if job->>'content' is distinct from 'Synthetic memory' then raise exception 'bad memory claim'; end if;
  perform public.finish_delivery((job->>'id')::uuid,(job->>'lease')::uuid,'synthetic');
  if not exists(select from public.memory_sync where state='indexed' and interaction_id=req_id) then raise exception 'sync failed'; end if;
  update public.member_access set held=false where user_id=u_emp;
  if not public.replace_admin_grants(biz_id,u_founder,u_emp,array['team'],gen_random_uuid()) then raise exception 'grant failed'; end if;
  if public.replace_admin_grants(biz_id,u_emp,u_founder,array['team'],gen_random_uuid()) then raise exception 'forwarded'; end if;
  if not public.replace_admin_grants(biz_id,u_founder,u_emp,null,gen_random_uuid()) then raise exception 'revoke failed'; end if;
  perform public.transition_task(biz_id,p_id,t1,u_emp,1,'submitted','QA work',gen_random_uuid());
  if exists(select from public.transition_task(biz_id,p_id,t1,u_emp,1,'submitted','duplicate',gen_random_uuid())) then raise exception 'version bypass'; end if;
  perform public.transition_task(biz_id,p_id,t1,u_founder,2,'approved',null,gen_random_uuid());
  perform public.transition_task(biz_id,p_id,t1,u_emp,3,'completed',null,gen_random_uuid());
  if not exists(select from public.tasks where id=t1 and state='completed' and version=4) then raise exception 'transition failed'; end if;
  raise warning 'PG17 RUNTIME ALL CHECKS PASSED';
end $$;
"""


def run() -> None:
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("PG")}
    suffix = ".exe" if os.name == "nt" else ""
    pg = BIN / ("postgres" + suffix)
    version = subprocess.check_output([pg, "--version"], text=True, env=env)
    print(version.strip())
    with tempfile.TemporaryDirectory(prefix="cm-pg17-") as tmp:
        cluster = Path(tmp) / "db"
        password = Path(tmp) / "init.txt"
        password.write_text(secrets.token_urlsafe(32) + "\n", encoding="ascii")
        print(f"Initializing disposable PG17 cluster in {tmp}...", flush=True)
        subprocess.run(
            [
                str(BIN / ("initdb" + suffix)),
                "-D",
                str(cluster),
                "-U",
                "design_admin",
                "--auth=scram-sha-256",
                "--pwfile",
                str(password),
                "--no-sync",
                "--locale=C",
                "-E",
                "UTF8",
            ],
            env=env,
            check=True,
            capture_output=True,
            timeout=45,
        )
        print("Cluster initialized; applying 0001-0018 + runtime checks...", flush=True)
        chunks = ["begin;", STUB]
        for fname in ORDERED_MIGRATIONS:
            path = MIGRATIONS_DIR / fname
            if not path.is_file():
                raise FileNotFoundError(f"Missing migration file: {path}")
            chunks.append(path.read_text(encoding="utf-8-sig"))
        chunks.append(RUNTIME_TESTS)
        chunks.append("rollback;")
        sql = "\n".join(line for chunk in chunks for line in chunk.splitlines() if line.strip())
        result = subprocess.run(
            [pg, "--single", "-D", cluster, "-j", "postgres"],
            env=env,
            input=(sql + "\n\n").encode("utf-8"),
            capture_output=True,
            cwd=tmp,
            timeout=60,
        )
        log = (result.stderr + result.stdout).decode(errors="replace")
        for line in log.splitlines():
            if any(k in line for k in ("PG17 RUNTIME", "FATAL:", "ERROR:", "PANIC:")):
                print(line[:300])
        if result.returncode != 0 or "PG17 RUNTIME ALL CHECKS PASSED" not in log or any(
            k in log for k in ("ERROR:", "FATAL:", "PANIC:")
        ):
            print("TAIL LOG:\n" + log[-2000:])
            raise RuntimeError(f"PostgreSQL 17 validation failed (code={result.returncode})")
        print(f"Verified {len(ORDERED_MIGRATIONS)} migrations + negative checks cleanly on PostgreSQL 17.")


if __name__ == "__main__":
    run()
