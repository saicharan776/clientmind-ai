# Database Schema & Migrations

**Phase 6.2C.1 staging initialization** - follow [the correction report](../docs/phase-6.2C.1-correction-report.md). The legacy schema.sql and older runbook omit mandatory ACL and integrity steps. Do not execute them as an installation procedure. Files 0001a and 0002a must accompany their base files in the same transactions.

## Historical references

- `migrations/0001_initial_schema.sql` — All 10 core tables + `client_assignments` + `business_invitations`, UUID primary keys, composite foreign keys, indexes, and `updated_at` triggers.
- `migrations/0002_rls_policies.sql` — `auth.users` profile sync trigger, `SECURITY DEFINER` tenant/role helper functions, and strict Row Level Security (RLS) policies.
- `schema.sql` — Consolidated psql entrypoint loading both migrations in order.

See `docs/database.md` for table definitions and the RBAC isolation matrix.
