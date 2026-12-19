-- Service-only dispatch, with source-specific keys and leased work.
alter table public.outbox add column lease_id uuid, add column recipient uuid references public.users(id);
create unique index one_mail_per_event on public.outbox(event_id,recipient) where topic='message_email';
create index outbox_expired on public.outbox(lease_until) where state='leased';

create function public.queue_project_memory() returns trigger language plpgsql
security invoker set search_path='' as $$
declare ev bigint;
begin
  insert into public.memory_sync(business_id,client_id,interaction_id,bank_id,state)
    select new.business_id,new.client_id,new.interaction_id,b.hindsight_bank_id,'pending'
    from public.businesses b where b.id=new.business_id;
  insert into public.events(business_id,actor_kind,action,object_kind,object_id,trace_id,result)
    values(new.business_id,'system','project.memory.queued','interaction',new.interaction_id,gen_random_uuid(),'allowed')
    returning id into ev;
  insert into public.outbox(event_id,topic,dedupe_key,state)
    values(ev,'project_memory',new.interaction_id,'queued');
  return new;
end $$;
create trigger project_memory_queue after insert on public.project_memory
for each row execute function public.queue_project_memory();

create function public.claim_delivery(p_topic text) returns jsonb language plpgsql
security invoker set search_path='' as $$
declare job public.outbox; details jsonb;
begin
  if p_topic not in ('message_email','project_memory') then return null; end if;
  select * into job from public.outbox where topic=p_topic and
    ((state='queued' and run_after<=clock_timestamp()) or (state='leased' and lease_until<clock_timestamp()))
    order by run_after,id for update skip locked limit 1;
  if not found then return null; end if;
  if p_topic='message_email' then
    select jsonb_build_object('email',u.email) into details
    from public.events e
    join public.channels ch on ch.business_id=e.business_id and ch.id=e.object_id
    join public.projects p on (p.business_id,p.id)=(ch.business_id,ch.project_id)
    join public.company_state cs on cs.business_id=p.business_id and cs.state='active'
    join public.clients c on c.business_id=p.business_id and c.id=p.client_id
    join public.business_members b on b.business_id=p.business_id and b.user_id=job.recipient
    join public.member_access m on m.business_id=b.business_id and m.user_id=b.user_id
    join public.users u on u.id=b.user_id
    join public.account_state a on a.user_id=u.id and a.state='active'
    left join public.notification_preferences f on f.user_id=u.id
    where e.id=job.event_id and e.action='company.message.sent' and b.status='active' and not m.held
      and coalesce(f.email_enabled,true) and coalesce(f.digest_mode,'immediate')<>'off'
      and p.state in ('active','closed') and c.deleted_at is null and c.status<>'archived'
      and ((m.access_kind='client' and ch.audience='client' and c.portal_user_id=u.id and p.published_at is not null)
        or (m.access_kind<>'client' and exists(select from public.project_staff s
          where (s.business_id,s.project_id,s.user_id)=(p.business_id,p.id,u.id) and s.ended_at is null)
          and (b.role='owner' or (m.access_kind='employee' and exists(select from public.client_assignments x
            where (x.business_id,x.client_id,x.user_id)=(p.business_id,p.client_id,u.id)))
          or (m.access_kind='admin' and exists(select from public.admin_grants g
            where g.business_id=p.business_id and g.user_id=u.id and g.capability='messages')))));
  else
    select jsonb_build_object('bank',s.bank_id,'client',s.client_id,'project',m.project_id,
      'interaction',i.id,'content',i.content,'audience',m.audience,'occurred',i.occurred_at) into details
    from public.events e
    join public.memory_sync s on s.business_id=e.business_id and s.interaction_id=e.object_id
    join public.project_memory m on m.business_id=s.business_id and m.interaction_id=s.interaction_id
    join public.interactions i on i.business_id=s.business_id and i.id=s.interaction_id
    join public.company_state cs on cs.business_id=s.business_id and cs.state='active'
    join public.clients c on c.business_id=s.business_id and c.id=s.client_id
    join public.projects p on p.business_id=m.business_id and p.id=m.project_id
    where e.id=job.event_id and e.action='project.memory.queued' and s.state='pending'
      and c.deleted_at is null and c.status<>'archived' and p.state in ('active','closed')
      and (m.audience='internal' or (i.is_shared_with_client and p.published_at is not null))
      and (i.source_type<>'document' or exists(select from public.documents d
        where d.business_id=i.business_id and d.interaction_id=i.id and d.extraction_status='verified'));
  end if;
  if details is null or job.attempts>=5 then
    update public.outbox set state=case when details is null then 'cancelled' else 'failed' end,
      lease_id=null,lease_until=null where id=job.id;
    if p_topic='project_memory' then
      update public.memory_sync set state=case when details is null then 'disabled' else 'failed' end,
        checked_at=now() where interaction_id=job.dedupe_key and state='pending';
    end if;
    return jsonb_build_object('skipped',true);
  end if;
  update public.outbox set state='leased',attempts=attempts+1,lease_id=gen_random_uuid(),
    lease_until=clock_timestamp()+interval '2 minutes' where id=job.id returning * into job;
  return details || jsonb_build_object('id',job.id,'lease',job.lease_id,'key',job.dedupe_key);
end $$;

create function public.finish_delivery(p_id uuid,p_lease uuid,p_ref text) returns boolean
language plpgsql security invoker set search_path='' as $$
declare job public.outbox;
begin
  update public.outbox set state=case when nullif(p_ref,'') is not null then 'sent'
      when attempts>=5 then 'failed' else 'queued' end,
    lease_id=null, lease_until=null,provider_ref=left(p_ref,256),
    run_after=clock_timestamp()+interval '30 seconds'*(2^attempts)
    where id=p_id and state='leased' and lease_id=p_lease and lease_until>clock_timestamp()
    returning * into job;
  if not found then return false; end if;
  if job.topic='project_memory' then
    update public.memory_sync set checked_at=now(),remote_reference=job.provider_ref,
      state=case job.state when 'sent' then 'indexed' when 'failed' then 'failed' else 'pending' end
      where interaction_id=job.dedupe_key and state='pending';
  end if;
  return true;
end $$;
revoke all on function public.queue_project_memory(),public.claim_delivery(text),public.finish_delivery(uuid,uuid,text)
from public,anon,authenticated;
grant execute on function public.claim_delivery(text),public.finish_delivery(uuid,uuid,text) to service_role;
