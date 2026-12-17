-- Read only, PostgreSQL 17+. After 0010 only. Expect zero rows before test data.
-- An error must never be treated as pass; only zero rows on error-free completion certifies readiness.
with expected(kind,name) as (values
  ('table', 'users'),
  ('table', 'businesses'),
  ('table', 'business_members'),
  ('table', 'clients'),
  ('table', 'client_assignments'),
  ('table', 'business_invitations'),
  ('table', 'interactions'),
  ('table', 'documents'),
  ('table', 'commitments'),
  ('table', 'ai_sessions'),
  ('table', 'memory_audit'),
  ('table', 'notifications'),
  ('index', 'idx_business_members_user'),
  ('index', 'idx_business_members_business'),
  ('index', 'idx_clients_business'),
  ('index', 'idx_clients_portal_user'),
  ('index', 'idx_client_assignments_user'),
  ('index', 'idx_client_assignments_client'),
  ('index', 'idx_business_invitations_email'),
  ('index', 'idx_interactions_client'),
  ('index', 'interactions_memory_fts'),
  ('index', 'idx_documents_client'),
  ('index', 'idx_commitments_client_status'),
  ('index', 'idx_commitments_assigned'),
  ('index', 'idx_ai_sessions_client_user'),
  ('index', 'idx_memory_audit_business_client'),
  ('index', 'idx_notifications_user_unread'),
  ('index', 'documents_per_client_sha256'),
  ('index', 'idx_ai_sessions_history'),
  ('index', 'idx_commitments_upcoming'),
  ('index', 'one_owner_per_business'),
  ('index', 'idx_notification_client'),
  ('index', 'idx_document_interaction'),
  ('index', 'idx_commitment_interaction'),
  ('function', 'set_updated_at'),
  ('function', 'handle_new_auth_user'),
  ('function', 'is_business_member'),
  ('function', 'has_business_role'),
  ('function', 'can_access_client'),
  ('function', 'can_access_client_item'),
  ('function', 'approve_client_document'),
  ('function', 'create_workspace_with_owner'),
  ('function', 'accept_workspace_invitation'),
  ('function', 'record_bank_state'),
  ('function', 'check_assignment_staff'),
  ('function', 'create_client_with_assignment')
), policies(name,tbl) as (values
  ('users_select_self_or_coworker', 'users'),
  ('users_update_self', 'users'),
  ('businesses_select_member', 'businesses'),
  ('businesses_update_owner', 'businesses'),
  ('business_members_select_scoped', 'business_members'),
  ('business_members_manage_owner', 'business_members'),
  ('clients_select_scoped', 'clients'),
  ('clients_insert_staff', 'clients'),
  ('clients_update_scoped', 'clients'),
  ('clients_delete_owner', 'clients'),
  ('client_assignments_select_scoped', 'client_assignments'),
  ('client_assignments_manage_owner', 'client_assignments'),
  ('business_invitations_owner', 'business_invitations'),
  ('interactions_select_scoped', 'interactions'),
  ('interactions_insert_scoped', 'interactions'),
  ('documents_select_scoped', 'documents'),
  ('documents_insert_staff', 'documents'),
  ('commitments_select_scoped', 'commitments'),
  ('commitments_manage_staff', 'commitments'),
  ('ai_sessions_scoped', 'ai_sessions'),
  ('memory_audit_select_scoped', 'memory_audit'),
  ('notifications_own', 'notifications')
), triggers(sch,tbl,name,tgtype,handler) as (values
  ('public', 'users', 'trg_users_updated_at', 19, 'set_updated_at'),
  ('public', 'businesses', 'trg_businesses_updated_at', 19, 'set_updated_at'),
  ('public', 'business_members', 'trg_business_members_updated_at', 19, 'set_updated_at'),
  ('public', 'clients', 'trg_clients_updated_at', 19, 'set_updated_at'),
  ('public', 'client_assignments', 'trg_client_assignments_updated_at', 19, 'set_updated_at'),
  ('public', 'business_invitations', 'trg_business_invitations_updated_at', 19, 'set_updated_at'),
  ('public', 'interactions', 'trg_interactions_updated_at', 19, 'set_updated_at'),
  ('public', 'documents', 'trg_documents_updated_at', 19, 'set_updated_at'),
  ('public', 'commitments', 'trg_commitments_updated_at', 19, 'set_updated_at'),
  ('public', 'ai_sessions', 'trg_ai_sessions_updated_at', 19, 'set_updated_at'),
  ('public', 'notifications', 'trg_notifications_updated_at', 19, 'set_updated_at'),
  ('public', 'memory_audit', 'trg_bank_state', 5, 'record_bank_state'),
  ('public', 'client_assignments', 'trg_assignment_staff', 23, 'check_assignment_staff'),
  ('auth', 'users', 'on_auth_user_created', 5, 'handle_new_auth_user')
)
select kind,name from expected e where not (
  (kind='table' and exists(select 1 from pg_class c join pg_namespace n on n.oid=c.relnamespace
    where n.nspname='public' and c.relname=e.name and c.relkind='r' and c.relrowsecurity))
  or (kind='index' and exists(select 1 from pg_index i join pg_class c on i.indexrelid=c.oid
    where c.relnamespace='public'::regnamespace and c.relname=e.name and i.indisvalid))
  or (kind='function' and exists(select 1 from pg_proc p where p.pronamespace='public'::regnamespace and p.proname=e.name))
)
union all select 'policy',name from policies e where not exists(
 select 1 from pg_policies p where p.schemaname='public' and p.tablename=e.tbl and p.policyname=e.name)
union all select 'trigger',name from triggers e where not exists(
 select 1 from pg_trigger t where t.tgrelid=to_regclass(e.sch||'.'||e.tbl) and t.tgname=e.name and t.tgenabled in ('O','A'))
union all select 'column','documents.file_sha256' where not exists(
 select 1 from information_schema.columns where table_schema='public' and table_name='documents' and column_name='file_sha256' and data_type='text')
union all select 'generated column',v.tbl||'.'||v.col from (values
 ('businesses','owner_role','owner'),
 ('clients','portal_role','client')
) v(tbl,col,val) where not exists(
 select 1 from pg_attribute a join pg_attrdef d on d.adrelid=a.attrelid and d.adnum=a.attnum
 where a.attrelid=to_regclass('public.'||v.tbl) and a.attname=v.col
   and a.attgenerated='s' and not a.attisdropped
   and pg_get_expr(d.adbin,d.adrelid) like '%'''||v.val||'''%')
union all select 'bucket','client-documents' where not exists(
 select 1 from storage.buckets where id='client-documents' and public is false and file_size_limit=5000000
 and cardinality(allowed_mime_types)=3 and allowed_mime_types @> array['application/pdf','application/vnd.openxmlformats-officedocument.wordprocessingml.document','text/plain']::text[])
union all select 'unexpected public policy',p.tablename||'.'||p.policyname
from pg_policies p where p.schemaname='public'
and not exists(select from policies e where e.name=p.policyname and e.tbl=p.tablename)
union all select 'unexpected public table',c.relname::text from pg_class c
where c.relnamespace='public'::regnamespace and c.relkind in ('r','p','f')
and not exists(select from expected e where e.kind='table' and e.name=c.relname)
union all select 'storage object policy',policyname::text from pg_policies
where schemaname='storage' and tablename='objects'
union all select 'storage RLS','objects' where not exists(
 select from pg_class where oid=to_regclass('storage.objects') and relrowsecurity)
union all select 'storage service role',v.priv from (values ('SELECT'),('INSERT'),('DELETE')) v(priv)
where not has_table_privilege('service_role','storage.objects',v.priv)
union all select 'unexpected bucket','non-application bucket' where exists(
 select from storage.buckets where id <> 'client-documents')
union all select 'check required role',r from (values ('service_role'),('anon'),('authenticated')) v(r)
where not exists(select from pg_roles where rolname=r and rolbypassrls=(r='service_role'))
union all select 'browser table access',r||' '||e.name
from expected e cross join (values ('anon'),('authenticated')) b(r)
where e.kind='table' and (has_table_privilege(r,to_regclass('public.'||e.name),
 'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER,MAINTAIN')
 or has_any_column_privilege(r,to_regclass('public.'||e.name),'SELECT,INSERT,UPDATE,REFERENCES'))
union all select 'browser schema create',r from (values ('anon'),('authenticated')) b(r)
where has_schema_privilege(r,'public','CREATE')
union all select 'browser function access',r||' '||p.proname from pg_proc p
cross join (values ('anon'),('authenticated')) b(r)
where p.pronamespace='public'::regnamespace and has_function_privilege(r,p.oid,'EXECUTE')
 and exists(select from expected e where e.kind='function' and e.name=p.proname)
union all select 'service non-rpc execute',p.proname::text from pg_proc p
where p.pronamespace='public'::regnamespace
 and p.proname in ('set_updated_at','handle_new_auth_user','is_business_member',
   'has_business_role','can_access_client','can_access_client_item',
   'record_bank_state','check_assignment_staff')
 and has_function_privilege('service_role',p.oid,'EXECUTE')
union all select 'function mode, owner or path',p.proname::text from pg_proc p
where p.pronamespace='public'::regnamespace
 and exists(select from expected e where e.kind='function' and e.name=p.proname)
 and (not coalesce('search_path=""'=any(p.proconfig),false)
      or p.prosecdef<>(p.proname in ('handle_new_auth_user','is_business_member',
      'has_business_role','can_access_client','can_access_client_item'))
      or p.proowner is distinct from (select relowner from pg_class where oid=to_regclass('public.businesses')))
union all select 'auth trigger owner permissions',p.proname::text
from pg_trigger t join pg_proc p on p.oid=t.tgfoid
where t.tgrelid=to_regclass('auth.users') and t.tgname='on_auth_user_created'
 and not (
   p.prosecdef
   and has_table_privilege(p.proowner,to_regclass('public.users'),'SELECT')
   and has_table_privilege(p.proowner,to_regclass('public.users'),'INSERT')
   and has_table_privilege(p.proowner,to_regclass('public.users'),'UPDATE')
 )
union all select 'duplicate identity index','documents_per_client_sha256' where not exists(
 select from pg_index where indexrelid=to_regclass('public.documents_per_client_sha256')
 and indrelid=to_regclass('public.documents') and indisunique and indisvalid
 and pg_get_indexdef(indexrelid) like '%(business_id, client_id, file_sha256)%'
 and pg_get_expr(indpred,indrelid) like '%file_sha256 IS NOT NULL%')
union all select 'extension','pgcrypto' where not exists(select from pg_extension where extname='pgcrypto')
union all select 'unexpected RPC overload',e.name from expected e where e.kind='function'
 and (select count(*) from pg_proc p where p.pronamespace='public'::regnamespace and p.proname=e.name)<>1
union all select 'wrong trigger handler or timing',e.name from triggers e join pg_trigger t
 on t.tgrelid=to_regclass(e.sch||'.'||e.tbl) and t.tgname=e.name
where t.tgfoid is distinct from to_regprocedure('public.'||e.handler||'()')::oid
 or (t.tgtype & 95) <> e.tgtype
union all select 'unexpected application rows',v.src from (
 select 'auth.users' as src where exists(select 1 from auth.users)
 union all select 'storage.objects' where exists(select 1 from storage.objects)
 union all select 'public.users' where exists(select 1 from public.users)
 union all select 'public.businesses' where exists(select 1 from public.businesses)
 union all select 'public.business_members' where exists(select 1 from public.business_members)
 union all select 'public.clients' where exists(select 1 from public.clients)
 union all select 'public.client_assignments' where exists(select 1 from public.client_assignments)
 union all select 'public.business_invitations' where exists(select 1 from public.business_invitations)
 union all select 'public.interactions' where exists(select 1 from public.interactions)
 union all select 'public.documents' where exists(select 1 from public.documents)
 union all select 'public.commitments' where exists(select 1 from public.commitments)
 union all select 'public.ai_sessions' where exists(select 1 from public.ai_sessions)
 union all select 'public.memory_audit' where exists(select 1 from public.memory_audit)
 union all select 'public.notifications' where exists(select 1 from public.notifications)
) v
union all select 'missing or invalid constraint',v.tbl||'.'||v.con
from (values
 ('users','profile_identity'),
 ('businesses','bank_state'),
 ('businesses','bank_identity'),
 ('businesses','business_bank_pair'),
 ('business_members','membership_role_key'),
 ('business_members','active_owner'),
 ('business_members','membership_inviter'),
 ('businesses','workspace_owner'),
 ('clients','portal_member'),
 ('clients','client_creator'),
 ('client_assignments','assigning_member'),
 ('business_invitations','invitation_target'),
 ('business_invitations','invitation_sender'),
 ('interactions','interaction_scope'),
 ('interactions','interaction_creator'),
 ('documents','document_interaction'),
 ('documents','document_uploader'),
 ('documents','document_verifier'),
 ('documents','document_approval'),
 ('documents','document_size'),
 ('documents','document_path'),
 ('commitments','commitment_interaction'),
 ('commitments','commitment_creator'),
 ('commitments','commitment_assignee'),
 ('commitments','commitment_approver'),
 ('ai_sessions','session_member'),
 ('memory_audit','audit_client'),
 ('memory_audit','audit_bank'),
 ('memory_audit','audit_actor'),
 ('notifications','notification_client'),
 ('notifications','notification_recipient')
) v(tbl,con) where not exists(select from pg_constraint c
 where c.conrelid=to_regclass('public.'||v.tbl) and c.conname=v.con and c.convalidated)
union all select 'FK action or scope',v.con from (values
 ('profile_identity','users','auth.users','r',null::text,'id','id'),
 ('workspace_owner','businesses','public.business_members','a',null,'id,created_by,owner_role','business_id,user_id,role'),
 ('membership_inviter','business_members','public.business_members','n','invited_by','business_id,invited_by','business_id,user_id'),
 ('portal_member','clients','public.business_members','a',null,'business_id,portal_user_id,portal_role','business_id,user_id,role'),
 ('client_creator','clients','public.business_members','a',null,'business_id,created_by','business_id,user_id'),
 ('assigning_member','client_assignments','public.business_members','a',null,'business_id,assigned_by','business_id,user_id'),
 ('invitation_sender','business_invitations','public.business_members','a',null,'business_id,invited_by','business_id,user_id'),
 ('interaction_creator','interactions','public.business_members','a',null,'business_id,created_by','business_id,user_id'),
 ('document_interaction','documents','public.interactions','r',null,'interaction_id,business_id,client_id','id,business_id,client_id'),
 ('document_uploader','documents','public.business_members','a',null,'business_id,uploaded_by','business_id,user_id'),
 ('document_verifier','documents','public.business_members','r',null,'business_id,verified_by','business_id,user_id'),
 ('commitment_interaction','commitments','public.interactions','n','interaction_id','interaction_id,business_id,client_id','id,business_id,client_id'),
 ('commitment_creator','commitments','public.business_members','a',null,'business_id,created_by','business_id,user_id'),
 ('commitment_assignee','commitments','public.business_members','a',null,'business_id,assigned_to','business_id,user_id'),
 ('commitment_approver','commitments','public.business_members','a',null,'business_id,approved_by','business_id,user_id'),
 ('session_member','ai_sessions','public.business_members','a',null,'business_id,user_id','business_id,user_id'),
 ('audit_client','memory_audit','public.clients','r',null,'client_id,business_id','id,business_id'),
 ('audit_bank','memory_audit','public.businesses','r',null,'business_id,hindsight_bank_id','id,hindsight_bank_id'),
 ('audit_actor','memory_audit','public.business_members','a',null,'business_id,actor_user_id','business_id,user_id'),
 ('notification_client','notifications','public.clients','n','client_id','client_id,business_id','id,business_id'),
 ('notification_recipient','notifications','public.business_members','a',null,'business_id,user_id','business_id,user_id')
) v(con,tbl,parent,action,cleared,cols,refcols) where not exists(
 select from pg_constraint c where c.conname=v.con and c.contype='f'
 and c.conrelid=to_regclass('public.'||v.tbl) and c.confrelid=to_regclass(v.parent)
 and c.confdeltype::text=v.action
 and (select string_agg(a.attname,',' order by k.n) from unnest(c.conkey) with ordinality k(num,n)
   join pg_attribute a on a.attrelid=c.conrelid and a.attnum=k.num)=v.cols
 and (select string_agg(a.attname,',' order by k.n) from unnest(c.confkey) with ordinality k(num,n)
   join pg_attribute a on a.attrelid=c.confrelid and a.attnum=k.num)=v.refcols
 and (v.cleared is null or c.confdelsetcols=array[(select a.attnum from pg_attribute a
   where a.attrelid=c.conrelid and a.attname=v.cleared)]))
union all select 'unchanged legacy foreign key',c.conname::text from pg_constraint c
where c.connamespace='public'::regnamespace and c.conname in
 ('documents_interaction_id_fkey','commitments_interaction_id_fkey','memory_audit_client_id_business_id_fkey',
 'notifications_client_id_business_id_fkey','memory_audit_business_id_fkey',
 'business_members_invited_by_fkey','documents_verified_by_fkey')
union all select 'owner FK','workspace_owner' where not exists(select from pg_constraint
 where conrelid=to_regclass('public.businesses') and conname='workspace_owner' and condeferrable and condeferred)
union all select 'owner uniqueness','one_owner_per_business' where not exists(select from pg_index
 where indexrelid=to_regclass('public.one_owner_per_business')
 and indrelid=to_regclass('public.business_members')
 and indisunique and indisvalid
 and pg_get_indexdef(indexrelid) like '%(business_id)%'
 and pg_get_expr(indpred,indrelid) like '%role = ''owner''%')
union all select 'required column',v.col from (values ('documents','file_sha256'),('businesses','bank_status')) v(tbl,col)
where not exists(select from pg_attribute where attrelid=to_regclass('public.'||v.tbl)
 and attname=v.col and attnotnull and not attisdropped)
union all select 'required column','interactions.memory_meta' where not exists(
 select from information_schema.columns where table_schema='public' and table_name='interactions'
 and column_name='memory_meta' and data_type='jsonb')
union all select 'old signature','approve_client_document' where
 to_regprocedure('public.approve_client_document(uuid,uuid,uuid,uuid,text)') is not null
union all select 'service RPC',v.sig from (values
 ('public.create_workspace_with_owner(uuid,uuid,text,text,text,text,text)',array['p_id','p_owner','p_email','p_full_name','p_name','p_slug','p_industry'],'public.businesses'),
 ('public.accept_workspace_invitation(uuid,text,text,text)',array['p_actor','p_email','p_name','p_hash','accepted_business'],'uuid'),
 ('public.approve_client_document(uuid,uuid,uuid,uuid,text,boolean)',array['p_business','p_client','p_actor','p_doc','p_content','p_share'],'public.interactions'),
 ('public.create_client_with_assignment(uuid,uuid,uuid,text,text,text,text,text,text,boolean)',array['p_id','p_business','p_actor','p_name','p_email','p_phone','p_company','p_industry','p_notes','p_auto_assign'],'public.clients')
) v(sig,args,ret) where not exists(
 select 1 from pg_proc p
 where p.oid=to_regprocedure(v.sig)
   and has_function_privilege('service_role',p.oid,'EXECUTE')
   and p.proretset
   and p.proargnames=v.args
   and p.prorettype=to_regtype(v.ret)
)
union all select 'service schema','public' where not has_schema_privilege('service_role','public','USAGE')
union all select 'service table grant',e.name||' '||v.priv from expected e cross join
 (values ('SELECT'),('INSERT'),('UPDATE'),('DELETE'),('TRUNCATE'),('REFERENCES'),('TRIGGER'),('MAINTAIN')) v(priv)
where e.kind='table' and has_table_privilege('service_role',to_regclass('public.'||e.name),v.priv)
 is distinct from (case
 when v.priv in ('SELECT','INSERT') then e.name<>'notifications'
 when v.priv='UPDATE' then e.name in ('users','clients','client_assignments','interactions','documents','commitments')
 when v.priv='DELETE' then e.name='client_assignments' else false end)
union all select 'service column access',c.table_name||'.'||c.column_name||' '||v.priv
from information_schema.columns c
cross join (values ('SELECT'),('INSERT'),('UPDATE')) v(priv)
join expected e on e.kind='table' and e.name=c.table_name
where c.table_schema='public'
 and has_column_privilege('service_role',to_regclass('public.'||c.table_name),c.column_name,v.priv)
 is distinct from (case
 when v.priv in ('SELECT','INSERT') then c.table_name<>'notifications'
 when v.priv='UPDATE' then (
   c.table_name in ('users','clients','client_assignments','interactions','documents','commitments')
   or (c.table_name='businesses' and c.column_name in ('bank_status','name','industry'))
   or (c.table_name='business_members' and c.column_name='status')
   or (c.table_name='business_invitations' and c.column_name in ('status','accepted_at'))
 ) else false end)
union all select 'service column update',c.table_name||'.'||c.column_name
from information_schema.columns c where c.table_schema='public'
 and c.table_name in ('businesses','business_members','business_invitations','memory_audit','notifications','ai_sessions')
 and has_column_privilege('service_role',to_regclass('public.'||c.table_name),c.column_name,'UPDATE')
 is distinct from ((c.table_name='businesses' and c.column_name in ('bank_status','name','industry'))
 or (c.table_name='business_members' and c.column_name='status')
 or (c.table_name='business_invitations' and c.column_name in ('status','accepted_at')))
order by 1,2;
