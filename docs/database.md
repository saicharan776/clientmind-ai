# ClientMind AI — Database Architecture

## Overview

ClientMind AI uses **Supabase PostgreSQL** with strict multi-tenant business isolation, UUID primary keys, composite foreign keys to prevent cross-business references, automatic `updated_at` triggers, and **PostgreSQL Row Level Security (RLS)** on every table.

## Tables

| # | Table | Purpose | Tenant Isolation Key |
|---|-------|---------|----------------------|
| 1 | `users` | Mirrors `auth.users` profile (`id`, `email`, `full_name`, `avatar_url`) | `id = auth.uid()` |
| 2 | `businesses` | Business workspace root, `hindsight_bank_id` (`biz_<uuid>`), retention policy | `is_business_member(id)` |
| 3 | `business_members` | User membership & role (`owner`, `employee`, `client`) per business | `business_id` |
| 4 | `clients` | Client profiles; optional `portal_user_id` for `client` role access | `business_id` + `can_access_client` |
| 5 | `client_assignments` | Maps `employee` users to specific `clients` within the same business | Composite FKs to `clients` & `business_members` |
| 6 | `business_invitations` | SHA-256 hashed invitation tokens for onboarding employees/clients | `business_id` (owner only) |
| 7 | `interactions` | Manual notes, conversations, document-linked logs, and client portal entries | `business_id` + `can_access_client_item` |
| 8 | `documents` | Uploaded `.pdf`, `.docx`, `.txt` metadata, extraction & verification status | `business_id` + `can_access_client_item` |
| 9 | `commitments` | Promises, deadlines, approvals, follow-ups with human approval tracking | `business_id` + `can_access_client_item` |
| 10 | `ai_sessions` | Conversational AI Assistant threads per `(business_id, client_id, user_id)` | `business_id` + `can_access_client` |
| 11 | `memory_audit` | Immutable audit log of Hindsight (`create_bank`, `retain`, `recall`, `reflect`, `list`, `correct`, `delete`) | `business_id` |
| 12 | `notifications` | In-app notifications per user and business | `user_id = auth.uid()` |

## Role-Based Access Control Matrix (RLS + FastAPI)

| Role | Scope |
|------|-------|
| `owner` | Full access to all clients, interactions, documents, commitments, team invitations, client assignments, and memory audit logs within their `business_id`. |
| `employee` | Access **only** to clients explicitly assigned to them in `client_assignments` within their `business_id`. Cannot manage team invitations or assignments. |
| `client` | Access **only** to their own linked `clients` row (`portal_user_id = auth.uid()`) and records where `is_shared_with_client = TRUE`. Can submit `portal` interactions. No access to internal team notes, AI assistant sessions, or memory audit logs. |

## Applying Migrations in Supabase

1. Open the Supabase SQL Editor (or run via `supabase db push` / `psql`).
2. Execute `database/migrations/0001_initial_schema.sql`.
3. Execute `database/migrations/0002_rls_policies.sql`.
4. Create a private Supabase Storage bucket named `client-documents` and restrict object paths to `{business_id}/{client_id}/*` accessed via signed URLs from the FastAPI backend.
