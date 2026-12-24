"""CRM-137: đồng bộ Migration 011/012 giữa migration SQL, docs/database/schema.sql, backend/models.py,
backend/migrations/runner.py và kiểm chứng seed DEMO-03/04/05 (docs/database/seed_songnhat_demo.sql).

Không cần PostgreSQL: các kiểm tra tĩnh + runner chạy trên engine PostgreSQL giả (ghi lại SQL) và SQLite.
Việc kiểm chứng trên PostgreSQL 17 thật được thực hiện bằng Docker (xem báo cáo CRM-137).
"""
from __future__ import annotations

import asyncio
import re
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.asyncio import create_async_engine

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import app.main as _app_main  # noqa: E402, F401
import models  # noqa: E402
from migrations import runner  # noqa: E402

MIGRATIONS_DIR = BACKEND_DIR / "migrations"
MIGRATION_011 = MIGRATIONS_DIR / "011_add_customer_context_and_commitment_columns.sql"
MIGRATION_012 = MIGRATIONS_DIR / "012_add_estimated_cost_vnd_budget.sql"
SCHEMA_SQL = REPO_ROOT / "docs" / "database" / "schema.sql"
SEED_SQL = REPO_ROOT / "docs" / "database" / "seed_songnhat_demo.sql"

TABLE_TO_MODEL = {
    "copilot_packages": models.CopilotPackage,
    "tickets": models.Ticket,
    "ticket_notes": models.TicketNote,
    "ai_usage_meters": models.AIUsageMeter,
    "ai_package_usage_meters": models.AIPackageUsageMeter,
}


# --------------------------------------------------------------------------------------------
# Helpers: SQL parsing
# --------------------------------------------------------------------------------------------
def _norm(sql: str) -> str:
    return re.sub(r"\s+", " ", sql.strip()).upper()


def _strip_comments(sql: str) -> str:
    return re.sub(r"--[^\n]*", "", sql)


def _split_top_level(text: str, sep: str = ",") -> list[str]:
    parts, depth, cur = [], 0, []
    for ch in text:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == sep and depth == 0:
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    tail = "".join(cur).strip()
    if tail:
        parts.append("".join(cur))
    return parts


def alter_add_columns(sql: str) -> dict[tuple[str, str], str]:
    """Trả về {(table, column): normalized_definition} từ mọi ALTER TABLE ... ADD COLUMN IF NOT EXISTS."""
    result: dict[tuple[str, str], str] = {}
    for stmt in _strip_comments(sql).split(";"):
        m = re.match(r"\s*ALTER\s+TABLE\s+(\w+)\s+(ADD\s+COLUMN.*)$", stmt, re.S | re.I)
        if not m:
            continue
        table, rest = m.group(1).lower(), m.group(2)
        for clause in _split_top_level(rest):
            cm = re.match(r"\s*ADD\s+COLUMN\s+IF\s+NOT\s+EXISTS\s+(\w+)\s+(.*)$", clause, re.S | re.I)
            if cm:
                result[(table, cm.group(1).lower())] = _norm(cm.group(2).replace("::JSONB", ""))
    return result


def create_table_columns(sql: str, table: str) -> dict[str, str]:
    """Trả về {column: normalized_definition} của CREATE TABLE IF NOT EXISTS <table> (...) trong schema.sql."""
    clean = _strip_comments(sql)
    m = re.search(rf"CREATE TABLE IF NOT EXISTS {table}\s*\(", clean, re.I)
    assert m, f"CREATE TABLE {table} not found"
    depth, i = 1, m.end()
    while depth:
        depth += {"(": 1, ")": -1}.get(clean[i], 0)
        i += 1
    body = clean[m.end(): i - 1]
    cols: dict[str, str] = {}
    for item in _split_top_level(body):
        item = item.strip()
        first = item.split(None, 1)[0].upper() if item else ""
        if not item or first in {"CONSTRAINT", "PRIMARY", "UNIQUE", "CHECK", "FOREIGN"}:
            continue
        name, definition = item.split(None, 1)
        cols[name.lower()] = _norm(definition.replace("::JSONB", ""))
    return cols


def function_sql(sql: str) -> str:
    start = sql.index("CREATE OR REPLACE FUNCTION sync_ai_usage_meters_columns()")
    end = sql.index("$$ LANGUAGE plpgsql;", start) + len("$$ LANGUAGE plpgsql;")
    return _norm(sql[start:end])


EXPECTED_011_012 = {}
for _mig in (MIGRATION_011, MIGRATION_012):
    EXPECTED_011_012.update(alter_add_columns(_mig.read_text(encoding="utf-8")))

# Migration 011 (6 cột) + Migration 012 (5 cột; ai_usage_meters.total_cost_vnd/monthly_cost_cap_vnd tái khai báo)
EXPECTED_KEYS = {
    ("copilot_packages", "retrieval_latency_ms"),
    ("copilot_packages", "generation_latency_ms"),
    ("tickets", "internal_notes"),
    ("tickets", "approved_commercial_decision"),
    ("ticket_notes", "visibility"),
    ("ticket_notes", "is_recipient_disclosable"),
    ("ai_usage_meters", "estimated_cost_vnd"),
    ("ai_usage_meters", "total_cost_vnd"),
    ("ai_usage_meters", "monthly_cost_cap_vnd"),
    ("ai_package_usage_meters", "estimated_cost_vnd"),
    ("copilot_packages", "estimated_cost_vnd"),
}


# --------------------------------------------------------------------------------------------
# 1. Migration files
# --------------------------------------------------------------------------------------------
def test_migration_files_exist_lf_and_non_destructive():
    for path in (MIGRATION_011, MIGRATION_012):
        assert path.exists(), f"{path.name} must exist"
        raw = path.read_bytes()
        assert b"\r" not in raw, f"{path.name} must use LF"
        sql = raw.decode("utf-8")
        for forbidden in ("DROP TABLE", "DROP COLUMN", "TRUNCATE", "RENAME COLUMN", "DELETE FROM"):
            assert forbidden not in sql.upper(), f"{forbidden} found in {path.name}"
    assert set(EXPECTED_011_012) == EXPECTED_KEYS


# --------------------------------------------------------------------------------------------
# 2. schema.sql <-> migrations
# --------------------------------------------------------------------------------------------
def test_schema_sql_is_lf_and_idempotent_for_011_012():
    raw = SCHEMA_SQL.read_bytes()
    assert b"\r" not in raw, "schema.sql must use LF"
    schema = raw.decode("utf-8")
    for line in _strip_comments(schema).splitlines():
        if re.match(r"\s*(CREATE TABLE|CREATE INDEX|CREATE UNIQUE INDEX)\b", line, re.I):
            assert "IF NOT EXISTS" in line.upper(), f"non-idempotent DDL in schema.sql: {line.strip()}"
    for stmt in _strip_comments(schema).split(";"):
        if re.match(r"\s*ALTER\s+TABLE\s+\w+\s+ADD\s+COLUMN\b", stmt, re.I):
            for clause in re.findall(r"ADD\s+COLUMN\s+(IF\s+NOT\s+EXISTS)?", stmt, re.I):
                assert clause, f"ADD COLUMN without IF NOT EXISTS: {stmt.strip()[:80]}"


def test_schema_sql_contains_every_011_012_column_in_alter_and_create_table():
    schema = SCHEMA_SQL.read_text(encoding="utf-8")
    schema_alters = alter_add_columns(schema)
    for key, definition in EXPECTED_011_012.items():
        assert schema_alters.get(key) == definition, f"ALTER ADD COLUMN mismatch for {key}: {schema_alters.get(key)!r} != {definition!r}"
        created = create_table_columns(schema, key[0])
        assert created.get(key[1]) == definition, f"CREATE TABLE mismatch for {key}: {created.get(key[1])!r} != {definition!r}"


def test_schema_sql_sync_trigger_function_equals_migration_012_and_backfill_present():
    schema = SCHEMA_SQL.read_text(encoding="utf-8")
    mig12 = MIGRATION_012.read_text(encoding="utf-8")
    assert function_sql(schema) == function_sql(mig12)
    assert "NEW.estimated_cost_vnd := NEW.total_cost_vnd" in schema
    assert "CREATE TRIGGER trg_sync_ai_usage_meters_columns" in schema
    assert _norm("COALESCE(estimated_cost_vnd, 0) <> COALESCE(total_cost_vnd, 0)") in _norm(schema)


def test_schema_sql_verify_block_lists_every_table_and_new_columns():
    schema = SCHEMA_SQL.read_text(encoding="utf-8")
    verify = schema[schema.index("15. VERIFY DATABASE"):]
    for table in set(TABLE_TO_MODEL) | {"system_controls", "audit_logs", "case_events"}:
        assert f"'{table}'" in verify, f"{table} missing in VERIFY DATABASE"
    for table, col in EXPECTED_KEYS:
        assert f"('{table}', '{col}')" in verify, f"column {table}.{col} missing in VERIFY DATABASE"


# --------------------------------------------------------------------------------------------
# 3. models.py <-> migrations
# --------------------------------------------------------------------------------------------
_TYPE_MAP = {"INT": "INTEGER"}


def _expected_sql_type(definition: str) -> str:
    m = re.match(r"(\w+(?:\(\d+,\d+\)|\(\d+\))?)", definition)
    assert m
    t = m.group(1).replace(",", ", ")
    return _TYPE_MAP.get(t, t)


@pytest.mark.parametrize("key", sorted(EXPECTED_KEYS))
def test_models_match_migration_column_type_nullability_and_default(key):
    table, col_name = key
    definition = EXPECTED_011_012[key]
    model = TABLE_TO_MODEL[table]
    col = model.__table__.columns[col_name]

    assert col.type.compile(dialect=postgresql.dialect()).upper() == _expected_sql_type(definition)
    assert col.nullable is ("NOT NULL" not in definition)

    dm = re.search(r"DEFAULT (\S+)", definition)
    if dm:
        expected_default = dm.group(1).strip("'").lower()
        assert col.server_default is not None, f"{table}.{col_name} needs server_default={expected_default}"
        assert str(col.server_default.arg).strip("'").lower() == expected_default
    else:
        assert col.server_default is None


# --------------------------------------------------------------------------------------------
# 4. runner.py (PostgreSQL fake engine + SQLite)
# --------------------------------------------------------------------------------------------
class _FakeConn:
    def __init__(self, log: list[str]):
        self.log = log

    async def execute(self, stmt, *a, **kw):
        self.log.append(str(stmt))
        return SimpleNamespace(scalar=lambda: 0, fetchall=lambda: [], scalars=lambda: SimpleNamespace(first=lambda: None))

    async def run_sync(self, fn, *a, **kw):
        return None


class _FakePGEngine:
    dialect = SimpleNamespace(name="postgresql")

    def __init__(self):
        self.log: list[str] = []

    @asynccontextmanager
    async def begin(self):
        yield _FakeConn(self.log)


def _run_runner_on_fake_pg() -> list[str]:
    engine = _FakePGEngine()
    asyncio.run(runner.run_migrations(engine))
    return engine.log


def test_runner_executes_011_then_012_in_order_and_idempotently():
    first = _run_runner_on_fake_pg()
    second = _run_runner_on_fake_pg()
    assert first, "runner executed nothing on the PostgreSQL path"
    assert first == second, "runner must issue the same idempotent statement list on every run"

    flat = [_norm(s) for s in first]
    joined = "\n".join(flat)

    def idx(fragment: str) -> int:
        frag = _norm(fragment)
        for i, s in enumerate(flat):
            if frag in s:
                return i
        raise AssertionError(f"runner never executes: {fragment}")

    # Mọi cột 011/012: runner phải phát đúng DDL ADD COLUMN IF NOT EXISTS
    for (table, col), definition in EXPECTED_011_012.items():
        idx(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {col} {definition}")

    last_011 = max(idx("ALTER TABLE tickets ADD COLUMN IF NOT EXISTS internal_notes TEXT"),
                   idx("ALTER TABLE ticket_notes ADD COLUMN IF NOT EXISTS is_recipient_disclosable"))
    first_012 = min(
        idx("ALTER TABLE ai_package_usage_meters ADD COLUMN IF NOT EXISTS estimated_cost_vnd"),
        idx("ALTER TABLE ai_usage_meters ADD COLUMN IF NOT EXISTS estimated_cost_vnd"),
    )
    assert last_011 < first_012, "Migration 011 must run before Migration 012"
    # 010 (trigger bản đầu) trước 011/012; hàm trigger bản 012 sau cột estimated_cost_vnd
    assert idx("CREATE TRIGGER trg_sync_ai_usage_meters_columns") < idx("ALTER TABLE tickets ADD COLUMN IF NOT EXISTS internal_notes")
    fn_positions = [i for i, s in enumerate(flat) if "CREATE OR REPLACE FUNCTION SYNC_AI_USAGE_METERS_COLUMNS" in s]
    assert len(fn_positions) == 2 and fn_positions[1] > first_012
    assert "NEW.ESTIMATED_COST_VND := NEW.TOTAL_COST_VND" in flat[fn_positions[1]]

    # Hàm trigger trong runner khớp từng ký tự (sau chuẩn hóa khoảng trắng) với 012_*.sql
    assert function_sql(runner._SYNC_AI_USAGE_METERS_FUNCTION_SQL_012) == function_sql(MIGRATION_012.read_text(encoding="utf-8"))
    assert "ALTER TABLE COPILOT_PACKAGES ALTER COLUMN ESTIMATED_COST_VND SET DEFAULT 0" in joined

    for s in flat:
        assert not re.search(r"\b(DROP TABLE|DROP COLUMN|TRUNCATE)\b", s)


def test_runner_sqlite_adds_011_012_columns_and_is_rerunnable():
    async def _go():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        try:
            await runner.run_migrations(engine)
            await runner.run_migrations(engine)  # chạy lần 2: không lỗi
            async with engine.connect() as conn:
                return {
                    t: {c["name"] for c in await conn.run_sync(lambda sc, t=t: sa_inspect(sc).get_columns(t))}
                    for t in TABLE_TO_MODEL
                }
        finally:
            await engine.dispose()

    cols = asyncio.run(_go())
    for table, col in EXPECTED_KEYS:
        assert col in cols[table], f"{table}.{col} missing after run_migrations"


# --------------------------------------------------------------------------------------------
# 5. Seed DEMO-03 / DEMO-04 / DEMO-05
# --------------------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def seed_text() -> str:
    raw = SEED_SQL.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf"), "seed must be UTF-8 without BOM"
    assert b"\r" not in raw, "seed must use LF"
    return raw.decode("utf-8")


def _crm137_section(seed: str) -> str:
    return seed[seed.index("-- 9. CRM-137"):seed.rindex("COMMIT;")]


def _passage_rows(seed: str) -> list[str]:
    rows = re.findall(r"INSERT INTO knowledge_passages [^\n]*\nSELECT [^\n]*\nFROM products pr WHERE [^\n]*;", seed)
    assert len(rows) >= 38
    return rows


def test_seed_crm137_section_is_idempotent(seed_text):
    section = _crm137_section(seed_text)
    # Mỗi câu lệnh kết thúc bằng ";\n" (dấu ; bên trong nội dung tiếng Việt không đứng cuối dòng)
    chunks = [c.strip() for c in re.split(r";\n", section)]
    inserts = [c for c in chunks if re.search(r"^INSERT INTO \w+", c, re.M) and not c.startswith("DO $$")]
    assert len(inserts) == 19
    for stmt in inserts:
        assert "ON CONFLICT" in stmt, f"INSERT without ON CONFLICT: {stmt[:120]}"
    assert "DELETE FROM" not in section.upper() and "TRUNCATE" not in section.upper()
    assert seed_text.count("BEGIN;") == 1 and seed_text.rstrip().endswith("COMMIT;")


def test_seed_demo03_sd700_superseded_revision3_links_to_revision4(seed_text):
    old_id = "f48e8fef-4e93-553b-aaea-8d2eeabf7c0a"
    new_id = "95d5bd2a-9ff5-5507-9e4d-d9c5f70f72be"
    rows = {re.search(r"SELECT '([0-9a-f-]{36})'", r).group(1): r for r in _passage_rows(seed_text)}
    old, new = rows[old_id], rows[new_id]
    assert "'SD700-UM-V3'" in old and "FALSE, NULL, NULL" in old
    assert '"status": "superseded"' in old and f'"supersession_link": "{new_id}"' in old
    assert "TRUE, '2026-12-10T09:00:00+07:00'::timestamptz" in new and '"status": "current"' in new and '"revision": "v4.0"' in new
    section = _crm137_section(seed_text)
    assert f'"superseded_by": "{new_id}"' in section and f'"supersedes": "{old_id}"' in section
    assert '"revision_label": "Revision 4"' in section and '"revision_label": "Revision 3"' in section
    assert "'TK-20261215-D03'" in section and "EVT-D03-3" in section


def test_seed_demo04_sd700_ticket_and_no_encoder_diagram_or_22kw_in_curated_passages(seed_text):
    section = _crm137_section(seed_text)
    assert "'TK-20261215-D04C'" in section and "SN-SD700-1011" in section
    assert "sơ đồ đấu nối encoder" in section and "22 kW" in section
    assert "'[]'::jsonb" in section  # gói D04C không có citation (không bịa nguồn)

    for row in _passage_rows(seed_text):
        low = row.lower()
        assert not re.search(r"(^|[^0-9])22\s*kw", low), f"22 kW content found in curated passage: {row[:140]}"
        if "sd700" in low and "encoder" in low:
            assert not re.search(r"sơ đồ đấu (nối|dây)|wiring diagram|connection diagram", low), (
                f"encoder wiring diagram found in SD700 passage: {row[:140]}"
            )


def test_seed_demo05_emergency_escalation_routing_covers_all_five_tables(seed_text):
    section = _crm137_section(seed_text)
    chunks = [re.sub(r"^--[^\n]*\n", "", c.strip(), flags=re.M).strip() for c in re.split(r";\n", section)]
    d05 = [c for c in chunks if re.match(r"(?:INSERT INTO|UPDATE) \w+", c) and (("D05" in c) or ("DEMO-05" in c) or ("be14b9d5-edda-5cf9-b933-c7629c00313e" in c))]
    touched = {re.match(r"(?:INSERT INTO|UPDATE) (\w+)", s).group(1) for s in d05}
    assert {"tickets", "case_events", "ticket_notes", "copilot_packages", "audit_logs"} <= touched
    assert "EMERGENCY_SAFETY_ESCALATION" in section
    assert "Kỹ sư an toàn trực ca" in section
    assert "EVT-D05-3" in section and "EVT-D05-4" in section
    assert "'internal', FALSE" in section and "'customer', TRUE" in section  # DAT 07 visibility flags (migration 011)
