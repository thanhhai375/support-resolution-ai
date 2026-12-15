"""CRM-116: Unit tests for Migration 010 (ai_usage_meters, system_controls, OPS 02 latency split)
and synchronization of docs/database/schema.sql & backend/models.py.
"""
from __future__ import annotations

import asyncio
import re
import sys
import uuid
from decimal import Decimal
from pathlib import Path

from sqlalchemy import BigInteger, Boolean, Integer, Numeric, String, select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import app.main as _app_main  # noqa: E402, F401
from migrations.runner import run_migrations  # noqa: E402
from models import (  # noqa: E402
    AIPackageUsageMeter,
    AIUsageMeter,
    CopilotPackage,
    SystemControl,
)

MIGRATION_008 = BACKEND_DIR / "migrations" / "008_add_hold_and_procedural_metadata.sql"
MIGRATION_009 = BACKEND_DIR / "migrations" / "009_add_ai_usage_meters.sql"
MIGRATION_010 = BACKEND_DIR / "migrations" / "010_create_ai_usage_metering.sql"
SCHEMA_SQL = REPO_ROOT / "docs" / "database" / "schema.sql"


def test_migration_010_exists_lf_and_non_destructive():
    """Migration 010 must exist, use LF endings, be idempotent, and preserve CRM-106 Migration 009."""
    assert MIGRATION_008.exists(), "008_add_hold_and_procedural_metadata.sql must exist"
    assert MIGRATION_009.exists(), "009_add_ai_usage_meters.sql (CRM-106) must remain intact"
    assert MIGRATION_010.exists(), "010_create_ai_usage_metering.sql must exist"

    raw_bytes = MIGRATION_010.read_bytes()
    assert b"\r\n" not in raw_bytes, "010_create_ai_usage_metering.sql must use LF line endings"

    sql = raw_bytes.decode("utf-8")
    for forbidden in ("DROP TABLE", "DROP COLUMN", "TRUNCATE", "RENAME COLUMN"):
        assert not re.search(rf"\b{forbidden}\b", sql, re.IGNORECASE), (
            f"Forbidden destructive SQL '{forbidden}' found in 010_create_ai_usage_metering.sql"
        )

    assert "CREATE TABLE IF NOT EXISTS ai_usage_meters" in sql
    assert "CREATE TABLE IF NOT EXISTS system_controls" in sql
    assert "ON CONFLICT (control_key) DO NOTHING" in sql
    assert "'ai_generation_enabled'" in sql
    assert "CREATE OR REPLACE FUNCTION sync_ai_usage_meters_columns()" in sql
    assert "CREATE TRIGGER trg_sync_ai_usage_meters_columns" in sql

    for col in (
        "month_key",
        "packages_count",
        "calls_count",
        "failed_calls",
        "hold_packages",
        "input_tokens_total",
        "output_tokens_total",
        "total_cost_vnd",
        "monthly_package_cap",
        "monthly_call_cap",
        "monthly_cost_cap_vnd",
        "updated_at",
    ):
        assert re.search(rf"\b{col}\b", sql), f"Missing ai_usage_meters column '{col}' in Migration 010"

    for col in ("retrieval_latency_ms", "generation_latency_ms", "estimated_cost_vnd"):
        assert re.search(rf"ADD COLUMN IF NOT EXISTS\s+{col}\b", sql, re.IGNORECASE), (
            f"Missing idempotent ADD COLUMN IF NOT EXISTS '{col}' in Migration 010"
        )


def test_schema_sql_synced_with_crm96_crm106_and_crm116():
    """docs/database/schema.sql must contain CRM-96 3 cols, CRM-116 3 cols, ai_usage_meters, system_controls & verify block."""
    schema_text = SCHEMA_SQL.read_text(encoding="utf-8")

    # 1. copilot_packages CREATE TABLE & ALTER TABLE ADD COLUMN IF NOT EXISTS
    match = re.search(
        r"CREATE TABLE IF NOT EXISTS copilot_packages\s*\((.*?)\);",
        schema_text,
        re.DOTALL | re.IGNORECASE,
    )
    assert match is not None, "CREATE TABLE IF NOT EXISTS copilot_packages not found in schema.sql"
    copilot_create_block = match.group(1)

    crm96_and_116_cols = (
        ("hold_reason_code", r"VARCHAR\(100\)"),
        ("manual_fallback", r"JSONB"),
        ("procedural_metadata", r"JSONB"),
        ("retrieval_latency_ms", r"INT"),
        ("generation_latency_ms", r"INT"),
        ("estimated_cost_vnd", r"NUMERIC\(12,\s*2\)"),
    )
    for col, type_pat in crm96_and_116_cols:
        assert re.search(rf"\b{col}\s+{type_pat}(?=[\s,;]|$)", copilot_create_block, re.IGNORECASE), (
            f"Column '{col}' with type '{type_pat}' missing in CREATE TABLE copilot_packages"
        )
        assert re.search(
            rf"ALTER TABLE copilot_packages\s+ADD COLUMN IF NOT EXISTS\s+{col}\s+{type_pat}(?=[\s,;]|$)",
            schema_text,
            re.IGNORECASE,
        ), f"Idempotent ALTER TABLE ADD COLUMN IF NOT EXISTS '{col}' missing in schema.sql"

    # 2. ai_usage_meters, ai_package_usage_meters, sync trigger, and system_controls
    assert "CREATE TABLE IF NOT EXISTS ai_usage_meters" in schema_text
    assert "CREATE TABLE IF NOT EXISTS ai_package_usage_meters" in schema_text
    assert "CREATE OR REPLACE FUNCTION sync_ai_usage_meters_columns()" in schema_text
    assert "CREATE TRIGGER trg_sync_ai_usage_meters_columns" in schema_text
    assert "CREATE TABLE IF NOT EXISTS system_controls" in schema_text
    assert "'ai_generation_enabled'" in schema_text
    assert "ON CONFLICT (control_key) DO NOTHING" in schema_text

    # 3. VERIFY DATABASE block lists all tables
    verify_idx = schema_text.find("VERIFY DATABASE")
    assert verify_idx != -1, "VERIFY DATABASE section missing in schema.sql"
    verify_block = schema_text[verify_idx:]
    for tbl in (
        "users",
        "products",
        "categories",
        "knowledge_passages",
        "tickets",
        "ticket_notes",
        "copilot_packages",
        "run_ingestion_batches",
        "import_quarantine",
        "case_events",
        "customer_product_links",
        "audit_logs",
        "deletion_ledgers",
        "revoked_tokens",
        "revoked_entities",
        "ai_usage_meters",
        "ai_package_usage_meters",
        "system_controls",
    ):
        assert f"'{tbl}'" in verify_block, f"Table '{tbl}' missing from VERIFY DATABASE block in schema.sql"


def test_orm_models_match_crm116_and_crm106_schema():
    """Verify AIUsageMeter, SystemControl, and CopilotPackage ORM columns and types."""
    # CopilotPackage: 3 CRM-96 + 3 CRM-116 columns
    cp_cols = CopilotPackage.__table__.columns
    for col in (
        "hold_reason_code",
        "manual_fallback",
        "procedural_metadata",
        "retrieval_latency_ms",
        "generation_latency_ms",
        "estimated_cost_vnd",
    ):
        assert col in cp_cols, f"CopilotPackage missing column '{col}'"

    assert isinstance(cp_cols["retrieval_latency_ms"].type, Integer)
    assert isinstance(cp_cols["generation_latency_ms"].type, Integer)
    assert isinstance(cp_cols["estimated_cost_vnd"].type, Numeric)
    assert cp_cols["estimated_cost_vnd"].type.precision == 12
    assert cp_cols["estimated_cost_vnd"].type.scale == 2

    # AIUsageMeter: preserves CRM-106 + exposes CRM-115/116 columns
    assert AIUsageMeter.__tablename__ == "ai_usage_meters"
    um_cols = AIUsageMeter.__table__.columns
    expected_um_cols = {
        # CRM-106
        "id",
        "year_month",
        "package_count",
        "call_count",
        "total_calls",
        "success_calls",
        "failed_calls",
        "retry_calls",
        "hold_calls",
        "input_tokens",
        "output_tokens",
        "extra_status_counts",
        "created_at",
        "updated_at",
        # CRM-115 / CRM-116
        "month_key",
        "packages_count",
        "calls_count",
        "hold_packages",
        "input_tokens_total",
        "output_tokens_total",
        "total_cost_vnd",
        "monthly_package_cap",
        "monthly_call_cap",
        "monthly_cost_cap_vnd",
    }
    assert expected_um_cols <= set(um_cols.keys())
    assert isinstance(um_cols["input_tokens_total"].type, BigInteger)
    assert isinstance(um_cols["output_tokens_total"].type, BigInteger)
    assert isinstance(um_cols["total_cost_vnd"].type, Numeric)
    assert um_cols["total_cost_vnd"].type.precision == 14
    assert um_cols["total_cost_vnd"].type.scale == 2
    assert isinstance(um_cols["monthly_cost_cap_vnd"].type, Numeric)
    assert um_cols["monthly_package_cap"].default.arg == 800
    assert um_cols["monthly_call_cap"].default.arg == 1600

    # AIPackageUsageMeter still intact
    assert AIPackageUsageMeter.__tablename__ == "ai_package_usage_meters"

    # SystemControl
    assert SystemControl.__tablename__ == "system_controls"
    sc_cols = SystemControl.__table__.columns
    assert set(sc_cols.keys()) == {"control_key", "is_enabled", "reason", "updated_by", "updated_at"}
    assert sc_cols["control_key"].primary_key is True
    assert isinstance(sc_cols["control_key"].type, String)
    assert sc_cols["control_key"].type.length == 64
    assert isinstance(sc_cols["is_enabled"].type, Boolean)
    assert sc_cols["is_enabled"].default.arg is True


def test_runner_idempotent_and_orm_roundtrip_sqlite(tmp_path: Path):
    """Run runner.run_migrations twice on SQLite and verify seed + ORM persistence."""
    db_file = tmp_path / "crm116_test.sqlite3"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_file.as_posix()}", future=True)
    SessionLocal = sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    async def _run():
        try:
            # Run migrations twice to verify idempotency
            await run_migrations(engine)
            await run_migrations(engine)

            async with SessionLocal() as session:
                # 1. Verify SEC-08 kill-switch seed
                ctrl = (
                    await session.execute(
                        select(SystemControl).where(SystemControl.control_key == "ai_generation_enabled")
                    )
                ).scalars().first()
                assert ctrl is not None, "Seeded 'ai_generation_enabled' control row missing"
                assert ctrl.is_enabled is True

                # 2. Verify AIUsageMeter bidirectional init & persistence
                meter = AIUsageMeter(
                    month_key="2026-12",
                    packages_count=12,
                    calls_count=20,
                    failed_calls=1,
                    hold_packages=2,
                    input_tokens_total=45000,
                    output_tokens_total=12000,
                    total_cost_vnd=Decimal("18500.50"),
                    monthly_cost_cap_vnd=Decimal("500000.00"),
                )
                session.add(meter)

                # 3. Verify CopilotPackage with OPS 02 latency split & cost + CRM-96 metadata
                pkg = CopilotPackage(
                    ticket_id=uuid.uuid4(),
                    case_summary="Drive overcurrent fault F0022",
                    missing_facts=[],
                    citations=[],
                    retrieval_latency_ms=145,
                    generation_latency_ms=1280,
                    estimated_cost_vnd=Decimal("320.75"),
                    hold_reason_code=None,
                    manual_fallback=None,
                    procedural_metadata={"whitelisted": True},
                )
                session.add(pkg)
                await session.commit()

                saved_meter = (
                    await session.execute(select(AIUsageMeter).where(AIUsageMeter.month_key == "2026-12"))
                ).scalars().first()
                assert saved_meter is not None
                assert saved_meter.year_month == "2026-12"
                assert saved_meter.package_count == 12
                assert saved_meter.packages_count == 12
                assert saved_meter.call_count == 20
                assert saved_meter.calls_count == 20
                assert saved_meter.hold_calls == 2
                assert saved_meter.hold_packages == 2
                assert saved_meter.input_tokens == 45000
                assert saved_meter.input_tokens_total == 45000
                assert saved_meter.output_tokens == 12000
                assert saved_meter.output_tokens_total == 12000
                assert saved_meter.monthly_package_cap == 800
                assert saved_meter.monthly_call_cap == 1600
                assert Decimal(str(saved_meter.total_cost_vnd)) == Decimal("18500.50")
                assert Decimal(str(saved_meter.monthly_cost_cap_vnd)) == Decimal("500000.00")

                saved_pkg = (
                    await session.execute(select(CopilotPackage).where(CopilotPackage.id == pkg.id))
                ).scalars().first()
                assert saved_pkg is not None
                assert saved_pkg.retrieval_latency_ms == 145
                assert saved_pkg.generation_latency_ms == 1280
                assert Decimal(str(saved_pkg.estimated_cost_vnd)) == Decimal("320.75")
                assert saved_pkg.procedural_metadata == {"whitelisted": True}
        finally:
            await engine.dispose()

    asyncio.run(_run())
