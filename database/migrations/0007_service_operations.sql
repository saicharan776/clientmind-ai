-- Execute after 0006 as one transaction. No direct application grants to browser roles.
-- Restore only operations used by the backend. RPCs run with caller privileges.
grant select, insert on public.users, public.businesses, public.business_members, public.clients,
 public.client_assignments, public.business_invitations, public.interactions, public.documents,
 public.commitments, public.ai_sessions, public.memory_audit to service_role;
grant update on public.users, public.clients, public.client_assignments,
 public.interactions, public.documents, public.commitments to service_role;
grant update (bank_status) on public.businesses to service_role;
grant update (status) on public.business_members to service_role;
grant update (status,accepted_at) on public.business_invitations to service_role;
grant delete on public.client_assignments to service_role;

create function public.create_workspace_with_owner(
 p_id uuid,p_owner uuid,p_email text,p_full_name text,p_name text,p_slug text,p_industry text
) returns setof public.businesses language plpgsql security invoker set search_path = '' as $fn$
declare workspace public.businesses;
begin
 insert into public.users(id,email,full_name) values(p_owner,lower(p_email),p_full_name)
 on conflict(id) do update set email=excluded.email,full_name=excluded.full_name;
 insert into public.businesses(id,name,slug,industry,created_by,hindsight_bank_id)
 values(p_id,btrim(p_name),p_slug,p_industry,p_owner,'biz_'||p_id::text) returning * into workspace;
 insert into public.business_members(business_id,user_id,role,status)
 values(p_id,p_owner,'owner','active');
 return next workspace;
end $fn$;

-- Row lock, membership, optional portal link and acceptance form one transaction.
create function public.accept_workspace_invitation(
 p_actor uuid,p_email text,p_name text,p_hash text
) returns table(accepted_business uuid) language plpgsql security invoker set search_path = '' as $fn$
declare invitation public.business_invitations;
begin
 select * into invitation from public.business_invitations i
 where i.token_hash=p_hash and i.status='pending' and lower(i.email)=lower(p_email)
 and i.expires_at>now() for update;
 if not found or invitation.expires_at<=clock_timestamp() then return; end if;
 if exists(select from public.business_members where business_id=invitation.business_id and user_id=p_actor)
 then return; end if;
 insert into public.users(id,email,full_name) values(p_actor,lower(p_email),p_name)
 on conflict(id) do update set email=excluded.email,full_name=excluded.full_name;
 insert into public.business_members(business_id,user_id,role,invited_by)
 values(invitation.business_id,p_actor,invitation.role,invitation.invited_by);
 if invitation.role='client' then
  update public.clients set portal_user_id=p_actor where id=invitation.client_id
   and business_id=invitation.business_id and deleted_at is null and portal_user_id is null;
  if not found then raise exception 'Portal link unavailable' using errcode='23514'; end if;
 end if;
 update public.business_invitations set status='accepted',accepted_at=now() where id=invitation.id;
 return query select invitation.business_id;
end $fn$;

-- Bank status is durable even if registration returns before a retry.
create function public.record_bank_state() returns trigger
 language plpgsql security invoker set search_path = '' as $fn$
begin
 if new.operation='create_bank' and new.status in ('success','failed') then
  update public.businesses set bank_status=case when new.status='success' then 'ready' else 'failed' end
   where id=new.business_id and hindsight_bank_id=new.hindsight_bank_id and bank_status<>'ready';
 end if;
 return new;
end $fn$;
create trigger trg_bank_state after insert on public.memory_audit
 for each row execute function public.record_bank_state();

create function public.check_assignment_staff() returns trigger
 language plpgsql security invoker set search_path = '' as $fn$
begin
 if not exists(select from public.business_members where business_id=new.business_id
    and user_id=new.user_id and status='active' and role in ('owner','employee')) then
  raise exception 'Assignment needs active staff' using errcode='23514';
 end if;
 return new;
end $fn$;
create trigger trg_assignment_staff before insert or update on public.client_assignments
 for each row execute function public.check_assignment_staff();

-- Replace the five-argument RPC deliberately. Avoid overloaded PostgREST signatures.
drop function public.approve_client_document(uuid,uuid,uuid,uuid,text);
create function public.approve_client_document(
 p_business uuid,p_client uuid,p_actor uuid,p_doc uuid,p_content text,p_share boolean default false
) returns setof public.interactions language plpgsql security invoker set search_path = '' as $fn$
declare note public.interactions;
begin
 if p_content is null or length(p_content)>20000 or p_content !~ '[^[:space:]]' then return; end if;
 perform 1 from public.clients c join public.business_members m on m.business_id=c.business_id
 where c.business_id=p_business and c.id=p_client and c.deleted_at is null and c.status<>'archived'
 and m.user_id=p_actor and m.status='active' and (m.role='owner' or
 (m.role='employee' and exists(select from public.client_assignments a where a.business_id=p_business
 and a.client_id=p_client and a.user_id=p_actor for share))) for share of c,m;
 if not found then return; end if;
 update public.documents set extraction_status='verified',verified_by=p_actor,verified_at=now(),
 extracted_text=p_content,is_shared_with_client=p_share
 where business_id=p_business and client_id=p_client and id=p_doc and extraction_status='extracted';
 if not found then return; end if;
 insert into public.interactions(business_id,client_id,created_by,source_type,channel,content,is_shared_with_client)
 values(p_business,p_client,p_actor,'document','document',p_content,p_share) returning * into note;
 update public.documents set interaction_id=note.id where id=p_doc and business_id=p_business and client_id=p_client;
 return next note;
end $fn$;

revoke all on function public.record_bank_state(),public.check_assignment_staff(),
 public.create_workspace_with_owner(uuid,uuid,text,text,text,text,text),
 public.accept_workspace_invitation(uuid,text,text,text),
 public.approve_client_document(uuid,uuid,uuid,uuid,text,boolean)
 from public,anon,authenticated,service_role;
grant execute on function public.create_workspace_with_owner(uuid,uuid,text,text,text,text,text),
 public.accept_workspace_invitation(uuid,text,text,text),
 public.approve_client_document(uuid,uuid,uuid,uuid,text,boolean) to service_role;
