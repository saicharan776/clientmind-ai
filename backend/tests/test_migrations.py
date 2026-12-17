from pathlib import Path

DATABASE_DIR = Path(__file__).resolve().parents[2] / "database"

REQUIRED_TABLES = [
    "users",
    "businesses",
    "business_members",
    "clients",
    "client_assignments",
    "business_invitations",
    "interactions",
    "documents",
    "commitments",
    "ai_sessions",
    "memory_audit",
    "notifications",
]


def test_initial_schema_defines_all_required_tables() -> None:
    schema_sql = (DATABASE_DIR / "migrations" / "0001_initial_schema.sql").read_text(
        encoding="utf-8"
    )
    for table in REQUIRED_TABLES:
        assert f"CREATE TABLE IF NOT EXISTS public.{table}" in schema_sql


def test_rls_migration_enables_rls_on_all_required_tables() -> None:
    rls_sql = (DATABASE_DIR / "migrations" / "0002_rls_policies.sql").read_text(
        encoding="utf-8"
    )
    for table in REQUIRED_TABLES:
        assert f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY;" in rls_sql
    assert "CREATE OR REPLACE FUNCTION public.can_access_client(" in rls_sql
    assert "CREATE OR REPLACE FUNCTION public.can_access_client_item(" in rls_sql


def test_document_migrations_static_contract():
    folder = DATABASE_DIR / "migrations"
    approve = (folder / "0003_activity.sql").read_text(encoding="utf-8")
    identity = (folder / "0004_document_identity.sql").read_text(encoding="utf-8")
    assert "and extraction_status='extracted'" in approve
    assert "if not found then return" in approve
    assert "from public, anon, authenticated" in approve
    assert "unique index" in identity
    assert "on public.documents(business_id,client_id,file_sha256)" in identity


def test_private_document_bucket_contract():
    from app.api.v1.activity import DOCUMENT_TYPES

    sql = (DATABASE_DIR / "migrations" / "0003_activity.sql").read_text(encoding="utf-8")
    assert "allowed_mime_types" in sql and "public is false" in sql
    assert "file_size_limit=5000000" in sql
    assert set(DOCUMENT_TYPES) == {"pdf", "txt", "docx"}
    for mime in DOCUMENT_TYPES.values():
        assert f"'{mime}'" in sql
