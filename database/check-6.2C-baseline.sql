-- Phase 6.2C. Read only. Confirm staging reference in Dashboard first.
-- Review every nonzero count. Do not treat existing objects as safe to overwrite.
select now() at time zone 'UTC' as checked_utc,
 current_setting('server_version_num') as pg_version,
 current_setting('server_version_num')::int >= 170000 as supported_target,
 current_user as ddl_role,
 (select count(*) from pg_roles where rolname in ('anon','authenticated','service_role')) as required_roles,
 (select rolbypassrls from pg_roles where rolname='service_role') as service_bypassrls,
 (select count(*) from pg_roles where rolname in ('anon','authenticated') and rolbypassrls) as unexpected_bypass,
 (select jsonb_agg(distinct pg_get_userbyid(a.grantee)||':'||a.privilege_type)
  from pg_default_acl d cross join lateral aclexplode(d.defaclacl) a
  where d.defaclrole=current_user::regrole and d.defaclobjtype='r'
    and d.defaclnamespace in (0,'public'::regnamespace)
    and (a.grantee=0 or pg_get_userbyid(a.grantee) in ('anon','authenticated','service_role'))) as creation_grants,
 (select count(*) from pg_policies where schemaname='public') as public_policies,
 (select count(*) from pg_extension where extname='pgcrypto') as pgcrypto_present,
 (select count(*) from pg_class where relnamespace='public'::regnamespace
  and relkind in ('r','p','v','m','f','S')) as public_relations,
 (select count(*) from pg_proc where pronamespace='public'::regnamespace
  and proname in ('set_updated_at','handle_new_auth_user','is_business_member',
  'has_business_role','can_access_client','can_access_client_item','approve_client_document','check_assignment_staff','record_bank_state',
   'create_workspace_with_owner','accept_workspace_invitation')) as matching_functions,
 (select count(*) from auth.users) as auth_users,
 (select count(*) from pg_trigger where tgrelid='auth.users'::regclass
  and not tgisinternal) as custom_auth_triggers,
 (select count(*) from storage.buckets) as buckets,
 (select count(*) from storage.objects) as object_metadata,
 (select relrowsecurity from pg_class where oid='storage.objects'::regclass) as storage_rls,
 (select count(*) from pg_policies where schemaname='storage' and tablename='objects') as object_policies,
 to_regclass('supabase_migrations.schema_migrations') is not null as history_table_exists,
 (select count(*) from pg_namespace where nspname not like 'pg_%'
  and nspname not in ('public','information_schema','auth','storage','extensions','graphql',
  'graphql_public','realtime','supabase_functions','supabase_migrations','vault','net',
  'pgbouncer','_realtime','_analytics','cron')) as other_schemas;
