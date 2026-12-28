"""Static security validation for Supabase SQL migrations and secret hygiene."""
from __future__ import annotations

import re
from pathlib import Path

MIGRATIONS_DIR = Path("supabase/migrations")


def _all_sql() -> str:
    files = sorted(MIGRATIONS_DIR.glob("*.sql"))
    assert len(files) >= 8, f"Expected >=8 migration files, found {len(files)}"
    return "\n\n".join(f.read_text(encoding="utf-8") for f in files)


def test_every_public_table_has_rls_and_explicit_crud_policies():
    sql = _all_sql()
    created_tables = re.findall(r"CREATE TABLE IF NOT EXISTS public\.(\w+)", sql)
    assert len(created_tables) >= 15

    rls_tables = set(re.findall(r"ALTER TABLE public\.(\w+) ENABLE ROW LEVEL SECURITY;", sql))
    missing_rls = set(created_tables) - rls_tables
    assert not missing_rls, f"Tables missing RLS: {missing_rls}"

    # Verify SELECT, INSERT, UPDATE, DELETE policies exist for every table
    for table in created_tables:
        for action in ("SELECT", "INSERT", "UPDATE", "DELETE"):
            pat = rf"CREATE POLICY\s+\w+\s+ON\s+public\.{table}\s+FOR\s+{action}\b"
            assert re.search(pat, sql), f"Missing {action} RLS policy on public.{table}"


def test_no_permissive_using_true_policies_and_private_bucket():
    sql = _all_sql()
    assert not re.search(r"USING\s*\(\s*true\s*\)", sql, re.IGNORECASE)
    assert "private-documents" in sql
    assert "public = FALSE" in sql or "'private-documents',\n    FALSE" in sql
    assert "prevent_owner_change" in sql
    assert "SECURITY DEFINER" in sql


def test_no_hardcoded_secrets_in_env_example_or_app_code():
    env_ex = Path(".env.example").read_text(encoding="utf-8")
    assert "sk-or-v1-" not in env_ex, "Live OpenRouter key must not appear in .env.example"
    assert "SUPABASE_URL=" in env_ex
    assert "SUPABASE_PUBLISHABLE_KEY=" in env_ex

    # Verify desktop code never embeds service_role key usage
    for py_file in Path("anvesh").rglob("*.py"):
        content = py_file.read_text(encoding="utf-8", errors="ignore")
        assert "SUPABASE_SERVICE_ROLE_KEY" not in content, f"Service role key referenced in {py_file}"
