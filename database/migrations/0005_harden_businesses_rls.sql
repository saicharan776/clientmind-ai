-- Proposed migration 0005: Harden tenant onboarding & membership tables against direct PostgREST writes.
-- Keeps SELECT RLS policies intact while requiring FastAPI (service_role) for workspace provisioning,
-- membership updates, invitations, and client assignments.
-- Note: Dropping businesses_insert_authenticated changes the public RLS policy count from 23 to 22.

DROP POLICY IF EXISTS businesses_insert_authenticated ON public.businesses;

REVOKE INSERT, UPDATE, DELETE ON
    public.businesses,
    public.business_members,
    public.business_invitations,
    public.client_assignments
FROM anon, authenticated;
