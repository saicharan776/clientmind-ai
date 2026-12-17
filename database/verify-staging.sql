-- Read only, PostgreSQL 17+. After 0004 before 0005. Expect zero rows before test data.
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
  ('index', 'idx_documents_client'),
  ('index', 'idx_commitments_client_status'),
  ('index', 'idx_commitments_assigned'),
  ('index', 'idx_ai_sessions_client_user'),
  ('index', 'idx_memory_audit_business_client'),
  ('index', 'idx_notifications_user_unread'),
  ('index', 'documents_per_client_sha256'),
  ('index', 'idx_ai_sessions_history'),
  ('index', 'idx_commitments_upcoming'),
  ('function', 'set_updated_at'),
  ('function', 'handle_new_auth_user'),
  ('function', 'is_business_member'),
  ('function', 'has_business_role'),
  ('function', 'can_access_client'),
  ('function', 'can_access_client_item'),
  ('function', 'approve_client_document')
), policies(name,tbl) as (values
  ('users_select_self_or_coworker', 'users'),
  ('users_update_self', 'users'),
  ('businesses_select_member', 'businesses'),
  ('businesses_insert_authenticated', 'businesses'),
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
), triggers(sch,tbl,name) as (values
  ('public', 'users', 'trg_users_updated_at'),
  ('public', 'businesses', 'trg_businesses_updated_at'),
  ('public', 'business_members', 'trg_business_members_updated_at'),
  ('public', 'clients', 'trg_clients_updated_at'),
  ('public', 'client_assignments', 'trg_client_assignments_updated_at'),
  ('public', 'business_invitations', 'trg_business_invitations_updated_at'),
  ('public', 'interactions', 'trg_interactions_updated_at'),
  ('public', 'documents', 'trg_documents_updated_at'),
  ('public', 'commitments', 'trg_commitments_updated_at'),
  ('public', 'ai_sessions', 'trg_ai_sessions_updated_at'),
  ('public', 'notifications', 'trg_notifications_updated_at'),
  ('auth', 'users', 'on_auth_user_created')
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
union all select 'function mode or path',p.proname::text from pg_proc p
where p.pronamespace='public'::regnamespace
 and exists(select from expected e where e.kind='function' and e.name=p.proname)
 and (not coalesce('search_path=""'=any(p.proconfig),false)
      or p.prosecdef<>(p.proname in ('handle_new_auth_user','is_business_member',
      'has_business_role','can_access_client','can_access_client_item')))
union all select 'duplicate identity index','documents_per_client_sha256' where not exists(
 select from pg_index where indexrelid=to_regclass('public.documents_per_client_sha256')
 and indrelid=to_regclass('public.documents') and indisunique and indisvalid
 and pg_get_indexdef(indexrelid) like '%(business_id, client_id, file_sha256)%'
 and pg_get_expr(indpred,indrelid) like '%file_sha256 IS NOT NULL%')
union all select 'extension','pgcrypto' where not exists(select from pg_extension where extname='pgcrypto')
union all select 'unexpected RPC overload',e.name from expected e where e.kind='function'
 and (select count(*) from pg_proc p where p.pronamespace='public'::regnamespace and p.proname=e.name)<>1
union all select 'wrong trigger handler',e.name from triggers e join pg_trigger t
 on t.tgrelid=to_regclass(e.sch||'.'||e.tbl) and t.tgname=e.name
where t.tgfoid is distinct from to_regprocedure('public.'||
 (case e.name when 'on_auth_user_created' then 'handle_new_auth_user'
 when 'trg_bank_state' then 'record_bank_state' when 'trg_assignment_staff' then 'check_assignment_staff'
 else 'set_updated_at' end)||'()')::oid
union all select 'unexpected application rows','auth or storage' where exists(select from auth.users)
 or exists(select from storage.objects)
union all select 'premature service access',e.name from expected e
where e.kind='table' and (has_table_privilege('service_role',to_regclass('public.'||e.name),
 'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER,MAINTAIN')
 or has_any_column_privilege('service_role',to_regclass('public.'||e.name),'SELECT,INSERT,UPDATE,REFERENCES'))
union all select 'approval grant','service_role' where not coalesce(has_function_privilege('service_role',
 to_regprocedure('public.approve_client_document(uuid,uuid,uuid,uuid,text)'),'EXECUTE'),false)
order by 1,2;
