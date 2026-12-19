-- Serialize delegation changes and keep revisions and decisions with their task updates.
create function public.replace_admin_grants(p_business uuid,p_actor uuid,p_target uuid,p_caps text[],p_trace uuid)
returns boolean language plpgsql security invoker set search_path='' as $$
begin
  perform 1 from public.member_access m
    join public.account_state a on a.user_id=m.user_id
    join public.company_state c on c.business_id=m.business_id
    where m.business_id=p_business and m.user_id=p_actor and m.base_role='owner'
      and not m.held and a.state='active' and c.state='active' for update of m;
  if not found or p_actor=p_target or cardinality(p_caps)=0 then return false; end if;
  perform 1 from public.member_access m join public.business_members b using(business_id,user_id)
    where m.business_id=p_business and m.user_id=p_target and m.base_role='employee'
      and (p_caps is null and m.access_kind='admin' or p_caps is not null and b.status='active')
    for update of m,b;
  if not found then return false; end if;
  delete from public.admin_grants where business_id=p_business and user_id=p_target;
  update public.member_access set access_kind=case when p_caps is null then 'employee' else 'admin' end,
    job=case when p_caps is null then 'general' end,version=version+1
    where business_id=p_business and user_id=p_target;
  insert into public.admin_grants(business_id,user_id,capability,granted_by)
    select distinct p_business,p_target,cap,p_actor from unnest(p_caps) cap;
  insert into public.events(business_id,actor,actor_kind,action,object_kind,object_id,trace_id,result,metadata)
    values(p_business,p_actor,'user',case when p_caps is null then 'company.admin.revoked' else 'company.admin.grants_updated' end,
      'member_access',p_target,p_trace,'allowed',jsonb_build_object('capabilities',p_caps));
  return true;
end $$;

create function public.transition_task(p_business uuid,p_project uuid,p_task uuid,p_actor uuid,
  p_version bigint,p_action text,p_text text,p_trace uuid)
returns setof public.tasks language plpgsql security invoker set search_path='' as $$
declare t public.tasks; m public.member_access; ev bigint; reviewer boolean; assigned boolean;
begin
  select ma.* into m from public.member_access ma
    join public.company_state c on c.business_id=ma.business_id
    join public.account_state a on a.user_id=ma.user_id
    join public.business_members b on b.business_id=ma.business_id and b.user_id=ma.user_id
    where ma.business_id=p_business and ma.user_id=p_actor and ma.base_role<>'client'
      and not ma.held and c.state='active' and a.state='active' and b.status='active' for share of ma,a,b,c;
  if not found then return; end if;
  select * into t from public.tasks where business_id=p_business and project_id=p_project and id=p_task for update;
  if not found or t.version<>p_version then return; end if;
  perform 1 from public.projects p join public.clients c on c.business_id=p.business_id and c.id=p.client_id
    where p.business_id=p_business and p.id=p_project and p.state='active'
      and c.deleted_at is null and c.status<>'archived' and (m.access_kind='admin' or exists(
        select from public.client_assignments ca where ca.business_id=p_business and ca.client_id=c.id and ca.user_id=p_actor));
  if not found then return; end if;
  reviewer:=m.base_role='owner' or (m.access_kind='admin' and exists(
    select from public.admin_grants where business_id=p_business and user_id=p_actor and capability='review'));
  assigned:=t.assignee is not distinct from p_actor and exists(select from public.project_staff
    where business_id=p_business and project_id=p_project and user_id=p_actor and ended_at is null);
  if p_action='in_progress' and assigned and t.state in ('assigned','changes_requested') then
    null;
  elsif p_action='submitted' and assigned and t.state in ('assigned','in_progress','changes_requested') then
    t.revision:=t.revision+1;
    insert into public.submissions(business_id,project_id,task_id,revision,submitted_by,work_summary,deadline_snapshot)
      values(p_business,p_project,p_task,t.revision,p_actor,p_text,t.due_at);
  elsif p_action in ('approved','changes_requested') and reviewer and t.state='submitted' and t.assignee<>p_actor then
    insert into public.decisions(business_id,project_id,task_id,revision,submitted_by,reviewer,outcome,reason)
      values(p_business,p_project,p_task,t.revision,t.assignee,p_actor,p_action,p_text);
  elsif p_action='completed' and t.state='approved' and (reviewer or assigned or exists(
    select from public.admin_grants where business_id=p_business and user_id=p_actor and capability='projects')) then
    t.completed_at:=clock_timestamp();
  else return;
  end if;
  update public.tasks set state=p_action, revision=t.revision,completed_at=t.completed_at,version=version+1
    where business_id=p_business and project_id=p_project and id=p_task returning * into t;
  insert into public.events(business_id,actor,actor_kind,action,object_kind,object_id,trace_id,result)
    values(p_business,p_actor,'user','company.task.'||p_action,'task',p_task,p_trace,'allowed') returning id into ev;
  insert into public.task_events(business_id,project_id,task_id,event_id,version,state,revision,due_at,assignee,is_leaf)
    values(p_business,p_project,p_task,ev,t.version,t.state,t.revision,t.due_at,t.assignee,
      not exists(select from public.tasks where business_id=p_business and project_id=p_project and parent_id=p_task));
  return next t;
end $$;
revoke all on function public.replace_admin_grants(uuid,uuid,uuid,text[],uuid),
  public.transition_task(uuid,uuid,uuid,uuid,bigint,text,text,uuid) from public,anon,authenticated;
grant execute on function public.replace_admin_grants(uuid,uuid,uuid,text[],uuid),
  public.transition_task(uuid,uuid,uuid,uuid,bigint,text,text,uuid) to service_role;
