-- Apply in Supabase after 0002. All application writes use the backend.
insert into storage.buckets(id,name,public,file_size_limit,allowed_mime_types)
values ('client-documents','client-documents',false,5000000,array[
 'application/pdf','application/vnd.openxmlformats-officedocument.wordprocessingml.document','text/plain'
])
on conflict (id) do nothing;

-- Never silently reuse a bucket with different access or upload settings.
do $$
begin
 if not exists (
   select 1 from storage.buckets where id='client-documents' and public is false
     and file_size_limit=5000000 and cardinality(allowed_mime_types)=3
     and allowed_mime_types @> array[
       'application/pdf','application/vnd.openxmlformats-officedocument.wordprocessingml.document','text/plain'
     ]::text[]
 ) then
   raise exception 'Review existing client document bucket before continuing';
 end if;
end $$;

revoke insert, update, delete on public.documents, public.interactions, public.commitments,
 public.ai_sessions, public.memory_audit from anon, authenticated;

create or replace function public.approve_client_document(
 p_business uuid, p_client uuid, p_actor uuid, p_doc uuid, p_content text
) returns setof public.interactions language plpgsql security invoker set search_path = '' as $$
declare note public.interactions;
begin
 if length(trim(p_content)) not between 1 and 20000 or not exists (
   select 1 from public.business_members m where m.business_id=p_business
   and m.user_id=p_actor and m.status='active' and (m.role='owner' or
   (m.role='employee' and exists(select 1 from public.client_assignments a
    where a.business_id=p_business and a.user_id=p_actor and a.client_id=p_client)))
 ) then return; end if;
 update public.documents set extraction_status='verified', verified_by=p_actor, verified_at=now(),
   extracted_text=p_content where id=p_doc and business_id=p_business and client_id=p_client
   and extraction_status='extracted';
 if not found then return; end if;
 insert into public.interactions(business_id,client_id,created_by,source_type,channel,content)
 values(p_business,p_client,p_actor,'document','document',p_content) returning * into note;
 update public.documents set interaction_id=note.id where id=p_doc and business_id=p_business and client_id=p_client;
 return next note;
end $$;
revoke all on function public.approve_client_document(uuid,uuid,uuid,uuid,text) from public, anon, authenticated;
grant execute on function public.approve_client_document(uuid,uuid,uuid,uuid,text) to service_role;
