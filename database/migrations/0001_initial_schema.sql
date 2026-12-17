-- Migration 0001: Initial ClientMind AI Multi-Tenant PostgreSQL Schema
-- Includes all 10 core tables + client_assignments + business_invitations

CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- Shared updated_at trigger function
CREATE OR REPLACE FUNCTION public.set_updated_at()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    NEW.updated_at = timezone('utc', now());
    RETURN NEW;
END;
$$;

-- 1. users (mirrors Supabase auth.users profile data)
CREATE TABLE IF NOT EXISTS public.users (
    id UUID PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    full_name TEXT NOT NULL,
    avatar_url TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now())
);

-- 2. businesses (tenant root)
CREATE TABLE IF NOT EXISTS public.businesses (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT NOT NULL CHECK (char_length(trim(name)) >= 2),
    slug TEXT NOT NULL UNIQUE,
    industry TEXT,
    hindsight_bank_id TEXT NOT NULL UNIQUE,
    retention_days INTEGER NOT NULL DEFAULT 365 CHECK (retention_days >= 30),
    created_by UUID NOT NULL REFERENCES public.users(id) ON DELETE RESTRICT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now())
);

-- 3. business_members (user membership + role per business)
CREATE TABLE IF NOT EXISTS public.business_members (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id UUID NOT NULL REFERENCES public.businesses(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('owner', 'employee', 'client')),
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'suspended')),
    invited_by UUID REFERENCES public.users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    UNIQUE (business_id, user_id)
);

-- 4. clients (business-owned client records; portal_user_id links optional client-role user)
CREATE TABLE IF NOT EXISTS public.clients (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id UUID NOT NULL REFERENCES public.businesses(id) ON DELETE CASCADE,
    name TEXT NOT NULL CHECK (char_length(trim(name)) >= 1),
    email TEXT,
    phone TEXT,
    company_name TEXT,
    industry TEXT,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'inactive', 'archived')),
    portal_user_id UUID REFERENCES public.users(id) ON DELETE SET NULL,
    notes TEXT,
    deleted_at TIMESTAMPTZ,
    created_by UUID NOT NULL REFERENCES public.users(id) ON DELETE RESTRICT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    UNIQUE (id, business_id),
    UNIQUE (business_id, portal_user_id)
);

-- 5. client_assignments (strict employee-to-client access mapping within same business)
CREATE TABLE IF NOT EXISTS public.client_assignments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id UUID NOT NULL REFERENCES public.businesses(id) ON DELETE CASCADE,
    client_id UUID NOT NULL,
    user_id UUID NOT NULL,
    assigned_by UUID NOT NULL REFERENCES public.users(id) ON DELETE RESTRICT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    UNIQUE (client_id, user_id),
    FOREIGN KEY (client_id, business_id)
        REFERENCES public.clients(id, business_id) ON DELETE CASCADE,
    FOREIGN KEY (business_id, user_id)
        REFERENCES public.business_members(business_id, user_id) ON DELETE CASCADE
);

-- Invitations for employee / client onboarding
CREATE TABLE IF NOT EXISTS public.business_invitations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id UUID NOT NULL REFERENCES public.businesses(id) ON DELETE CASCADE,
    email TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('employee', 'client')),
    client_id UUID,
    token_hash TEXT NOT NULL UNIQUE,
    invited_by UUID NOT NULL REFERENCES public.users(id) ON DELETE RESTRICT,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'accepted', 'revoked', 'expired')),
    expires_at TIMESTAMPTZ NOT NULL,
    accepted_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    FOREIGN KEY (client_id, business_id)
        REFERENCES public.clients(id, business_id) ON DELETE CASCADE
);

-- 6. interactions (manual notes, conversations, document-derived, or client portal submissions)
CREATE TABLE IF NOT EXISTS public.interactions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id UUID NOT NULL REFERENCES public.businesses(id) ON DELETE CASCADE,
    client_id UUID NOT NULL,
    created_by UUID NOT NULL REFERENCES public.users(id) ON DELETE RESTRICT,
    source_type TEXT NOT NULL CHECK (source_type IN ('manual', 'document', 'portal', 'integration')),
    channel TEXT NOT NULL DEFAULT 'notes',
    title TEXT,
    content TEXT NOT NULL,
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    is_shared_with_client BOOLEAN NOT NULL DEFAULT FALSE,
    hindsight_status TEXT NOT NULL DEFAULT 'pending' CHECK (hindsight_status IN ('pending', 'retained', 'failed')),
    hindsight_operation_id TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    FOREIGN KEY (client_id, business_id)
        REFERENCES public.clients(id, business_id) ON DELETE CASCADE
);

-- 7. documents (uploaded PDF, DOCX, TXT files & verified text extraction)
CREATE TABLE IF NOT EXISTS public.documents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id UUID NOT NULL REFERENCES public.businesses(id) ON DELETE CASCADE,
    client_id UUID NOT NULL,
    interaction_id UUID REFERENCES public.interactions(id) ON DELETE SET NULL,
    uploaded_by UUID NOT NULL REFERENCES public.users(id) ON DELETE RESTRICT,
    file_name TEXT NOT NULL,
    file_type TEXT NOT NULL CHECK (file_type IN ('pdf', 'docx', 'txt')),
    file_size_bytes BIGINT NOT NULL CHECK (file_size_bytes > 0),
    storage_path TEXT NOT NULL UNIQUE,
    extracted_text TEXT,
    extraction_status TEXT NOT NULL DEFAULT 'pending' CHECK (extraction_status IN ('pending', 'extracted', 'verified', 'failed')),
    verified_by UUID REFERENCES public.users(id) ON DELETE SET NULL,
    verified_at TIMESTAMPTZ,
    is_shared_with_client BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    FOREIGN KEY (client_id, business_id)
        REFERENCES public.clients(id, business_id) ON DELETE CASCADE
);

-- 8. commitments (promises, deadlines, approvals, follow-ups)
CREATE TABLE IF NOT EXISTS public.commitments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id UUID NOT NULL REFERENCES public.businesses(id) ON DELETE CASCADE,
    client_id UUID NOT NULL,
    interaction_id UUID REFERENCES public.interactions(id) ON DELETE SET NULL,
    assigned_to UUID REFERENCES public.users(id) ON DELETE SET NULL,
    created_by UUID NOT NULL REFERENCES public.users(id) ON DELETE RESTRICT,
    title TEXT NOT NULL,
    description TEXT,
    commitment_type TEXT NOT NULL DEFAULT 'follow_up' CHECK (commitment_type IN ('promise', 'deadline', 'approval', 'follow_up')),
    due_date TIMESTAMPTZ,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'in_progress', 'awaiting_approval', 'approved', 'completed', 'cancelled')),
    requires_approval BOOLEAN NOT NULL DEFAULT FALSE,
    approved_by UUID REFERENCES public.users(id) ON DELETE SET NULL,
    approved_at TIMESTAMPTZ,
    is_shared_with_client BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    FOREIGN KEY (client_id, business_id)
        REFERENCES public.clients(id, business_id) ON DELETE CASCADE
);

-- 9. ai_sessions (AI Client Assistant conversation history)
CREATE TABLE IF NOT EXISTS public.ai_sessions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id UUID NOT NULL REFERENCES public.businesses(id) ON DELETE CASCADE,
    client_id UUID NOT NULL,
    user_id UUID NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    title TEXT NOT NULL DEFAULT 'Client Assistant Session',
    messages JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    FOREIGN KEY (client_id, business_id)
        REFERENCES public.clients(id, business_id) ON DELETE CASCADE
);

-- 10. memory_audit (immutable audit trail for all Hindsight operations)
CREATE TABLE IF NOT EXISTS public.memory_audit (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id UUID NOT NULL REFERENCES public.businesses(id) ON DELETE CASCADE,
    client_id UUID,
    actor_user_id UUID NOT NULL REFERENCES public.users(id) ON DELETE RESTRICT,
    operation TEXT NOT NULL CHECK (operation IN ('create_bank', 'retain', 'recall', 'reflect', 'list', 'correct', 'delete')),
    hindsight_bank_id TEXT NOT NULL,
    hindsight_memory_id TEXT,
    hindsight_operation_id TEXT,
    status TEXT NOT NULL CHECK (status IN ('success', 'failed', 'denied')),
    request_summary TEXT,
    error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    FOREIGN KEY (client_id, business_id)
        REFERENCES public.clients(id, business_id) ON DELETE SET NULL
);

-- 11. notifications (alerts for follow-ups, approvals, invites, and memory updates)
CREATE TABLE IF NOT EXISTS public.notifications (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    business_id UUID NOT NULL REFERENCES public.businesses(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    client_id UUID,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    type TEXT NOT NULL DEFAULT 'info' CHECK (type IN ('info', 'commitment', 'approval', 'memory', 'invite')),
    is_read BOOLEAN NOT NULL DEFAULT FALSE,
    read_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    FOREIGN KEY (client_id, business_id)
        REFERENCES public.clients(id, business_id) ON DELETE SET NULL
);

-- Indexes for multi-tenant query performance
CREATE INDEX IF NOT EXISTS idx_business_members_user ON public.business_members(user_id, business_id) WHERE status = 'active';
CREATE INDEX IF NOT EXISTS idx_business_members_business ON public.business_members(business_id, role);
CREATE INDEX IF NOT EXISTS idx_clients_business ON public.clients(business_id) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_clients_portal_user ON public.clients(portal_user_id) WHERE portal_user_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_client_assignments_user ON public.client_assignments(user_id, business_id);
CREATE INDEX IF NOT EXISTS idx_client_assignments_client ON public.client_assignments(client_id, business_id);
CREATE INDEX IF NOT EXISTS idx_business_invitations_email ON public.business_invitations(lower(email), status);
CREATE INDEX IF NOT EXISTS idx_interactions_client ON public.interactions(business_id, client_id, occurred_at DESC);
CREATE INDEX IF NOT EXISTS idx_documents_client ON public.documents(business_id, client_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_commitments_client_status ON public.commitments(business_id, client_id, status, due_date);
CREATE INDEX IF NOT EXISTS idx_commitments_assigned ON public.commitments(assigned_to, status);
CREATE INDEX IF NOT EXISTS idx_ai_sessions_client_user ON public.ai_sessions(business_id, client_id, user_id);
CREATE INDEX IF NOT EXISTS idx_memory_audit_business_client ON public.memory_audit(business_id, client_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_notifications_user_unread ON public.notifications(user_id, business_id, is_read, created_at DESC);

-- Attach updated_at triggers
DO $$
DECLARE
    tbl TEXT;
BEGIN
    FOREACH tbl IN ARRAY ARRAY[
        'users',
        'businesses',
        'business_members',
        'clients',
        'client_assignments',
        'business_invitations',
        'interactions',
        'documents',
        'commitments',
        'ai_sessions',
        'notifications'
    ]
    LOOP
        EXECUTE format('DROP TRIGGER IF EXISTS trg_%I_updated_at ON public.%I;', tbl, tbl);
        EXECUTE format(
            'CREATE TRIGGER trg_%I_updated_at BEFORE UPDATE ON public.%I FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();',
            tbl,
            tbl
        );
    END LOOP;
END $$;
