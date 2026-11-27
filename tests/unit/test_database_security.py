"""Database security and RLS migration coverage tests."""

from pathlib import Path

import app.database.models.entities  # noqa: F401
from app.database.models.base import Base


def test_all_orm_tables_are_covered_by_rls_migrations() -> None:
    """Ensure every ORM table is listed in the RLS security migrations."""
    migrations_dir = Path(__file__).resolve().parents[2] / "migrations" / "versions"
    phase2_mig = (
        migrations_dir / "9f2d1e4a6b7c_phase2_security_and_audit.py"
    ).read_text(encoding="utf-8")
    phase4_mig = (
        migrations_dir / "h1c2d3e4f5a6_database_rls_and_grants_hardening.py"
    ).read_text(encoding="utf-8")
    combined = phase2_mig + "\n" + phase4_mig

    missing = [
        table_name
        for table_name in sorted(Base.metadata.tables.keys())
        if f'"{table_name}"' not in combined
    ]
    assert not missing, f"Tables missing RLS coverage in migrations: {missing}"


def test_phase4_migration_revokes_anon_and_isolates_actor_tables() -> None:
    migrations_dir = Path(__file__).resolve().parents[2] / "migrations" / "versions"
    phase4_mig = (
        migrations_dir / "h1c2d3e4f5a6_database_rls_and_grants_hardening.py"
    ).read_text(encoding="utf-8")

    assert "REVOKE ALL ON ALL TABLES IN SCHEMA public FROM anon, PUBLIC" in phase4_mig
    assert "actor_isolated_read" in phase4_mig
    assert "request.jwt.claim.sub" in phase4_mig
    assert "notification_preferences" in phase4_mig
    assert "notification_deliveries" in phase4_mig
