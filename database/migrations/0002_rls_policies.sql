-- Migration 0002: Strict PostgreSQL Row Level Security (RLS) & Auth Sync
-- Enforces complete business isolation and role-scoped access:
--   owner: all clients & records in their business
--   employee: ONLY clients assigned via client_assignments
--   client: ONLY their own linked client record and explicitly shared items

-- Helper: sync Supabase auth.users inserts into public.users
CREATE OR REPLACE FUNCTION public.handle_new_auth_user()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
BEGIN
    INSERT INTO public.users (id, email, full_name)
    VALUES (
        NEW.id,
        NEW.email,
        COALESCE(NEW.raw_user_meta_data ->> 'full_name', split_part(NEW.email, '@', 1))
    )
    ON CONFLICT (id) DO UPDATE
    SET email = EXCLUDED.email,
        full_name = COALESCE(NULLIF(EXCLUDED.full_name, ''), public.users.full_name);
    RETURN NEW;
END;
$$;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_schema = 'auth' AND table_name = 'users') THEN
        DROP TRIGGER IF EXISTS on_auth_user_created ON auth.users;
        CREATE TRIGGER on_auth_user_created
            AFTER INSERT ON auth.users
            FOR EACH ROW EXECUTE FUNCTION public.handle_new_auth_user();
    END IF;
END $$;

-- Security-definer membership & access helpers
CREATE OR REPLACE FUNCTION public.is_business_member(p_business_id UUID)
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
    SELECT EXISTS (
        SELECT 1
        FROM public.business_members bm
        WHERE bm.business_id = p_business_id
          AND bm.user_id = auth.uid()
          AND bm.status = 'active'
    );
$$;

CREATE OR REPLACE FUNCTION public.has_business_role(p_business_id UUID, p_roles TEXT[])
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
    SELECT EXISTS (
        SELECT 1
        FROM public.business_members bm
        WHERE bm.business_id = p_business_id
          AND bm.user_id = auth.uid()
          AND bm.status = 'active'
          AND bm.role = ANY(p_roles)
    );
$$;

CREATE OR REPLACE FUNCTION public.can_access_client(p_business_id UUID, p_client_id UUID)
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
    SELECT EXISTS (
        SELECT 1
        FROM public.business_members bm
        JOIN public.clients c ON c.id = p_client_id AND c.business_id = p_business_id
        WHERE bm.business_id = p_business_id
          AND bm.user_id = auth.uid()
          AND bm.status = 'active'
          AND c.deleted_at IS NULL
          AND (
              bm.role = 'owner'
              OR (
                  bm.role = 'employee'
                  AND EXISTS (
                      SELECT 1
                      FROM public.client_assignments ca
                      WHERE ca.business_id = p_business_id
                        AND ca.client_id = p_client_id
                        AND ca.user_id = auth.uid()
                  )
              )
              OR (
                  bm.role = 'client'
                  AND c.portal_user_id = auth.uid()
              )
          )
    );
$$;

CREATE OR REPLACE FUNCTION public.can_access_client_item(
    p_business_id UUID,
    p_client_id UUID,
    p_is_shared BOOLEAN
)
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
    SELECT EXISTS (
        SELECT 1
        FROM public.business_members bm
        JOIN public.clients c ON c.id = p_client_id AND c.business_id = p_business_id
        WHERE bm.business_id = p_business_id
          AND bm.user_id = auth.uid()
          AND bm.status = 'active'
          AND c.deleted_at IS NULL
          AND (
              bm.role = 'owner'
              OR (
                  bm.role = 'employee'
                  AND EXISTS (
                      SELECT 1
                      FROM public.client_assignments ca
                      WHERE ca.business_id = p_business_id
                        AND ca.client_id = p_client_id
                        AND ca.user_id = auth.uid()
                  )
              )
              OR (
                  bm.role = 'client'
                  AND c.portal_user_id = auth.uid()
                  AND p_is_shared = TRUE
              )
          )
    );
$$;

-- Enable RLS on every application table
ALTER TABLE public.users ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.businesses ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.business_members ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.clients ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.client_assignments ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.business_invitations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.interactions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.commitments ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ai_sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.memory_audit ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.notifications ENABLE ROW LEVEL SECURITY;

-- users policies
DROP POLICY IF EXISTS users_select_self_or_coworker ON public.users;
CREATE POLICY users_select_self_or_coworker ON public.users
    FOR SELECT
    USING (
        id = auth.uid()
        OR EXISTS (
            SELECT 1
            FROM public.business_members bm1
            JOIN public.business_members bm2 ON bm1.business_id = bm2.business_id
            WHERE bm1.user_id = auth.uid()
              AND bm1.status = 'active'
              AND bm1.role IN ('owner', 'employee')
              AND bm2.user_id = public.users.id
              AND bm2.status = 'active'
        )
    );

DROP POLICY IF EXISTS users_update_self ON public.users;
CREATE POLICY users_update_self ON public.users
    FOR UPDATE
    USING (id = auth.uid())
    WITH CHECK (id = auth.uid());

-- businesses policies
DROP POLICY IF EXISTS businesses_select_member ON public.businesses;
CREATE POLICY businesses_select_member ON public.businesses
    FOR SELECT
    USING (public.is_business_member(id));

DROP POLICY IF EXISTS businesses_insert_authenticated ON public.businesses;
CREATE POLICY businesses_insert_authenticated ON public.businesses
    FOR INSERT
    WITH CHECK (created_by = auth.uid());

DROP POLICY IF EXISTS businesses_update_owner ON public.businesses;
CREATE POLICY businesses_update_owner ON public.businesses
    FOR UPDATE
    USING (public.has_business_role(id, ARRAY['owner']))
    WITH CHECK (public.has_business_role(id, ARRAY['owner']));

-- business_members policies
DROP POLICY IF EXISTS business_members_select_scoped ON public.business_members;
CREATE POLICY business_members_select_scoped ON public.business_members
    FOR SELECT
    USING (
        user_id = auth.uid()
        OR public.has_business_role(business_id, ARRAY['owner'])
    );

DROP POLICY IF EXISTS business_members_manage_owner ON public.business_members;
CREATE POLICY business_members_manage_owner ON public.business_members
    FOR ALL
    USING (public.has_business_role(business_id, ARRAY['owner']))
    WITH CHECK (public.has_business_role(business_id, ARRAY['owner']));

-- clients policies
DROP POLICY IF EXISTS clients_select_scoped ON public.clients;
CREATE POLICY clients_select_scoped ON public.clients
    FOR SELECT
    USING (public.can_access_client(business_id, id));

DROP POLICY IF EXISTS clients_insert_staff ON public.clients;
CREATE POLICY clients_insert_staff ON public.clients
    FOR INSERT
    WITH CHECK (
        public.has_business_role(business_id, ARRAY['owner', 'employee'])
        AND created_by = auth.uid()
    );

DROP POLICY IF EXISTS clients_update_scoped ON public.clients;
CREATE POLICY clients_update_scoped ON public.clients
    FOR UPDATE
    USING (
        public.has_business_role(business_id, ARRAY['owner'])
        OR (
            public.has_business_role(business_id, ARRAY['employee'])
            AND public.can_access_client(business_id, id)
        )
    )
    WITH CHECK (
        public.has_business_role(business_id, ARRAY['owner'])
        OR (
            public.has_business_role(business_id, ARRAY['employee'])
            AND public.can_access_client(business_id, id)
        )
    );

DROP POLICY IF EXISTS clients_delete_owner ON public.clients;
CREATE POLICY clients_delete_owner ON public.clients
    FOR DELETE
    USING (public.has_business_role(business_id, ARRAY['owner']));

-- client_assignments policies
DROP POLICY IF EXISTS client_assignments_select_scoped ON public.client_assignments;
CREATE POLICY client_assignments_select_scoped ON public.client_assignments
    FOR SELECT
    USING (
        user_id = auth.uid()
        OR public.has_business_role(business_id, ARRAY['owner'])
    );

DROP POLICY IF EXISTS client_assignments_manage_owner ON public.client_assignments;
CREATE POLICY client_assignments_manage_owner ON public.client_assignments
    FOR ALL
    USING (public.has_business_role(business_id, ARRAY['owner']))
    WITH CHECK (public.has_business_role(business_id, ARRAY['owner']));

-- business_invitations policies
DROP POLICY IF EXISTS business_invitations_owner ON public.business_invitations;
CREATE POLICY business_invitations_owner ON public.business_invitations
    FOR ALL
    USING (public.has_business_role(business_id, ARRAY['owner']))
    WITH CHECK (public.has_business_role(business_id, ARRAY['owner']));

-- interactions policies
DROP POLICY IF EXISTS interactions_select_scoped ON public.interactions;
CREATE POLICY interactions_select_scoped ON public.interactions
    FOR SELECT
    USING (public.can_access_client_item(business_id, client_id, is_shared_with_client));

DROP POLICY IF EXISTS interactions_insert_scoped ON public.interactions;
CREATE POLICY interactions_insert_scoped ON public.interactions
    FOR INSERT
    WITH CHECK (
        created_by = auth.uid()
        AND (
            (
                public.has_business_role(business_id, ARRAY['owner', 'employee'])
                AND public.can_access_client(business_id, client_id)
            )
            OR (
                public.has_business_role(business_id, ARRAY['client'])
                AND public.can_access_client(business_id, client_id)
                AND source_type = 'portal'
                AND is_shared_with_client = TRUE
            )
        )
    );

-- documents policies
DROP POLICY IF EXISTS documents_select_scoped ON public.documents;
CREATE POLICY documents_select_scoped ON public.documents
    FOR SELECT
    USING (public.can_access_client_item(business_id, client_id, is_shared_with_client));

DROP POLICY IF EXISTS documents_insert_staff ON public.documents;
CREATE POLICY documents_insert_staff ON public.documents
    FOR INSERT
    WITH CHECK (
        uploaded_by = auth.uid()
        AND public.has_business_role(business_id, ARRAY['owner', 'employee'])
        AND public.can_access_client(business_id, client_id)
    );

-- commitments policies
DROP POLICY IF EXISTS commitments_select_scoped ON public.commitments;
CREATE POLICY commitments_select_scoped ON public.commitments
    FOR SELECT
    USING (public.can_access_client_item(business_id, client_id, is_shared_with_client));

DROP POLICY IF EXISTS commitments_manage_staff ON public.commitments;
CREATE POLICY commitments_manage_staff ON public.commitments
    FOR ALL
    USING (
        public.has_business_role(business_id, ARRAY['owner', 'employee'])
        AND public.can_access_client(business_id, client_id)
    )
    WITH CHECK (
        public.has_business_role(business_id, ARRAY['owner', 'employee'])
        AND public.can_access_client(business_id, client_id)
    );

-- ai_sessions policies (staff only, scoped to accessible client and own sessions or owner)
DROP POLICY IF EXISTS ai_sessions_scoped ON public.ai_sessions;
CREATE POLICY ai_sessions_scoped ON public.ai_sessions
    FOR ALL
    USING (
        public.has_business_role(business_id, ARRAY['owner', 'employee'])
        AND public.can_access_client(business_id, client_id)
        AND (user_id = auth.uid() OR public.has_business_role(business_id, ARRAY['owner']))
    )
    WITH CHECK (
        public.has_business_role(business_id, ARRAY['owner', 'employee'])
        AND public.can_access_client(business_id, client_id)
        AND user_id = auth.uid()
    );

-- memory_audit policies (owners read all business logs; employees read logs for assigned clients)
DROP POLICY IF EXISTS memory_audit_select_scoped ON public.memory_audit;
CREATE POLICY memory_audit_select_scoped ON public.memory_audit
    FOR SELECT
    USING (
        public.has_business_role(business_id, ARRAY['owner'])
        OR (
            public.has_business_role(business_id, ARRAY['employee'])
            AND client_id IS NOT NULL
            AND public.can_access_client(business_id, client_id)
        )
    );

-- notifications policies (users manage only their own notifications within active business)
DROP POLICY IF EXISTS notifications_own ON public.notifications;
CREATE POLICY notifications_own ON public.notifications
    FOR ALL
    USING (user_id = auth.uid() AND public.is_business_member(business_id))
    WITH CHECK (user_id = auth.uid() AND public.is_business_member(business_id));
