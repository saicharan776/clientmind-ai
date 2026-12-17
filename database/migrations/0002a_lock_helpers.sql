-- Same transaction as 0002. Direct application table access stays disabled.
alter function public.handle_new_auth_user() set search_path = '';
alter function public.is_business_member(uuid) set search_path = '';
alter function public.has_business_role(uuid,text[]) set search_path = '';
alter function public.can_access_client(uuid,uuid) set search_path = '';
alter function public.can_access_client_item(uuid,uuid,boolean) set search_path = '';
revoke all on function public.handle_new_auth_user(), public.is_business_member(uuid),
 public.has_business_role(uuid,text[]), public.can_access_client(uuid,uuid),
 public.can_access_client_item(uuid,uuid,boolean) from public, anon, authenticated, service_role;
-- Service-role traffic uses FastAPI authorization and BYPASSRLS.
-- Trigger invocation is independent of browser EXECUTE privileges.
