"""CRM-150: Unit tests kiểm chứng:
1. Seed 4 tài khoản demo chuẩn trong docs/database/seed_songnhat_demo.sql (idempotent ON CONFLICT (email) DO NOTHING)
   và xác thực mật khẩu hash bcrypt khớp backend (verify_password + auth_service.login).
2. Cấu hình Demo 1-lệnh trong docker-compose.yml (db-init nạp schema.sql nối tiếp seed_songnhat_demo.sql với ON_ERROR_STOP=1).
3. Đồng bộ hoàn toàn cột KnowledgePassage.product_id (UUID, NOT NULL, FK products.id ON DELETE RESTRICT, index) giữa models.py và schema.sql.
4. backend/migrations/runner.py tạo đủ 4 bảng WP-02 ingestion (run_ingestion_batches, import_quarantine, case_events, customer_product_links)
   cả trên SQLite/PostgreSQL lẫn khi chạy runner độc lập, và chỉ còn đúng 1 định nghĩa hàm sync_ai_usage_meters_columns().
5. Cây backend/alembic/ và backend/alembic.ini cũ đã bị xóa hoàn toàn.
6. Các file .sql trong docs/database/ và backend/migrations/ thuần LF (không có CRLF/CR).
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
from types import SimpleNamespace
import uuid

import pytest
from sqlalchemy import create_engine, inspect as sa_inspect
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import app.main as _app_main  # noqa: E402, F401
from app.core.security import verify_password  # noqa: E402
from app.repositories import user_repository  # noqa: E402
from app.services import auth_service  # noqa: E402
from migrations import runner  # noqa: E402
import models  # noqa: E402

SCHEMA_SQL = REPO_ROOT / "docs" / "database" / "schema.sql"
SEED_SQL = REPO_ROOT / "docs" / "database" / "seed_songnhat_demo.sql"
DOCKER_COMPOSE = REPO_ROOT / "docker-compose.yml"
RUNNER_PY = BACKEND_DIR / "migrations" / "runner.py"
MIGRATION_012 = BACKEND_DIR / "migrations" / "012_add_estimated_cost_vnd_budget.sql"

EXPECTED_DEMO_ACCOUNTS = {
    "admin@example.com": ("Admin@123", "ADMIN", "00000000-0000-0000-0000-000000000001"),
    "staff@example.com": ("Staff@123", "STAFF", "00000000-0000-0000-0000-000000000002"),
    "engineer@example.com": ("Engineer@123", "ENGINEER", "00000000-0000-0000-0000-000000000003"),
    "manager@example.com": ("Manager@123", "MANAGER", "00000000-0000-0000-0000-000000000004"),
}

WP02_INGESTION_TABLES = {
    "run_ingestion_batches",
    "import_quarantine",
    "case_events",
    "customer_product_links",
}


# ===========================================================================
# 1. Seed 4 tài khoản demo chuẩn & verify bcrypt hash
# ===========================================================================

def test_seed_has_4_rfp_demo_accounts_with_valid_bcrypt_hashes():
    raw = SEED_SQL.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf"), "seed_songnhat_demo.sql không được có UTF-8 BOM"
    assert b"\r" not in raw, "seed_songnhat_demo.sql phải thuần LF"
    seed_text = raw.decode("utf-8")

    match = re.search(
        r"INSERT\s+INTO\s+users\s*\(([^)]+)\)\s*VALUES\s*(.+?)\s*ON\s+CONFLICT\s*\(\s*email\s*\)\s*DO\s+NOTHING\s*;",
        seed_text,
        re.IGNORECASE | re.DOTALL,
    )
    assert match is not None, "Thiếu khối INSERT INTO users ... ON CONFLICT (email) DO NOTHING trong seed_songnhat_demo.sql"

    values_block = match.group(2)
    row_pattern = re.compile(
        r"\(\s*'([0-9a-f-]{36})'::uuid\s*,\s*'([^']+)'\s*,\s*'(\$2[aby]\$\d+\$[^']+)'\s*,\s*'([^']*)'\s*,\s*TRUE\s*,\s*'([A-Z]+)'::userrole",
        re.IGNORECASE,
    )
    parsed_rows = {
        email.lower(): (uid, pw_hash, full_name, role.upper())
        for uid, email, pw_hash, full_name, role in row_pattern.findall(values_block)
    }

    assert set(parsed_rows.keys()) == set(EXPECTED_DEMO_ACCOUNTS.keys()), (
        f"Danh sách tài khoản seed không khớp 4 vai trò RFP: {set(parsed_rows.keys())}"
    )

    # Xác thực từng bcrypt hash khớp mật khẩu demo chuẩn & đăng nhập thực qua auth_service
    saved_users = {k: dict(v) for k, v in user_repository._USERS.items()}
    try:
        for email, (expected_pw, expected_role, expected_uid) in EXPECTED_DEMO_ACCOUNTS.items():
            uid, pw_hash, full_name, db_role = parsed_rows[email]
            assert uid == expected_uid
            assert db_role == expected_role
            assert verify_password(expected_pw, pw_hash), f"Hash mật khẩu của {email} không khớp {expected_pw}"

            user_repository.cache_persisted_user(
                user_id=uid,
                email=email,
                password_hash=pw_hash,
                full_name=full_name,
                role=auth_service.DB_TO_AUTH_ROLE[db_role],
            )
            token = auth_service.login(email, expected_pw)
            resolved = auth_service.get_user_from_token(token)
            assert resolved is not None and resolved["email"] == email
            assert resolved["role"] == auth_service.DB_TO_AUTH_ROLE[expected_role]
    finally:
        user_repository._USERS.clear()
        user_repository._USERS.update(saved_users)


# ===========================================================================
# 2. Cấu hình Demo 1-lệnh trong docker-compose.yml
# ===========================================================================

def test_docker_compose_db_init_loads_schema_and_demo_seed_idempotently():
    content = DOCKER_COMPOSE.read_text(encoding="utf-8")
    db_init_idx = content.index("  db-init:")
    camunda_idx = content.index("  camunda:", db_init_idx)
    db_init_block = content[db_init_idx:camunda_idx]

    assert "./docs/database/schema.sql:/schema.sql:ro" in db_init_block
    assert "./docs/database/seed_songnhat_demo.sql:/seed_songnhat_demo.sql:ro" in db_init_block
    assert "ON_ERROR_STOP=1" in db_init_block
    assert "/schema.sql" in db_init_block
    assert "/seed_songnhat_demo.sql" in db_init_block
    assert db_init_block.index("/schema.sql") < db_init_block.index("/seed_songnhat_demo.sql")
    assert "SEED_DEMO_DATA: ${SEED_DEMO_DATA:-true}" in db_init_block


# ===========================================================================
# 3. Đồng bộ KnowledgePassage.product_id giữa models.py và schema.sql
# ===========================================================================

def test_knowledge_passage_product_id_synced_between_models_and_schema():
    schema_text = SCHEMA_SQL.read_text(encoding="utf-8")
    kp_match = re.search(
        r"CREATE\s+TABLE\s+IF\s+NOT\s+EXISTS\s+knowledge_passages\s*\((.+?)\);",
        schema_text,
        re.IGNORECASE | re.DOTALL,
    )
    assert kp_match is not None
    kp_ddl = kp_match.group(1)
    assert re.search(r"\bproduct_id\s+UUID\s+NOT\s+NULL\b", kp_ddl, re.IGNORECASE)
    assert re.search(
        r"CONSTRAINT\s+fk_knowledge_product\s+FOREIGN\s+KEY\s*\(\s*product_id\s*\)\s+REFERENCES\s+products\s*\(\s*id\s*\)\s+ON\s+DELETE\s+RESTRICT",
        kp_ddl,
        re.IGNORECASE | re.DOTALL,
    )
    assert re.search(
        r"CREATE\s+INDEX\s+IF\s+NOT\s+EXISTS\s+idx_knowledge_product\s+ON\s+knowledge_passages\s*\(\s*product_id\s*\)",
        schema_text,
        re.IGNORECASE,
    )

    col = models.KnowledgePassage.__table__.columns["product_id"]
    assert col.type.compile(dialect=postgresql.dialect()).upper() == "UUID"
    assert col.nullable is False, "KnowledgePassage.product_id phải là nullable=False khớp schema.sql"
    assert col.index is True, "KnowledgePassage.product_id phải có index=True khớp idx_knowledge_product"

    fks = list(col.foreign_keys)
    assert len(fks) == 1
    assert fks[0].target_fullname == "products.id"
    assert (fks[0].ondelete or "").upper() == "RESTRICT"

    # Kiểm chứng thực tế trên SQLite: thiếu product_id phải raise IntegrityError (NOT NULL)
    sync_engine = create_engine("sqlite:///:memory:")
    try:
        models.Base.metadata.create_all(sync_engine)
        Session = sessionmaker(bind=sync_engine)
        with Session() as sess:
            sess.add(
                models.KnowledgePassage(
                    id=uuid.uuid4(),
                    document_name="Test Missing Product",
                    page_number=1,
                    passage_content="Test content",
                    is_approved=False,
                )
            )
            with pytest.raises(IntegrityError):
                sess.commit()
    finally:
        sync_engine.dispose()


# ===========================================================================
# 4. runner.py: đủ 4 bảng WP-02 ingestion & 1 định nghĩa sync_ai_usage_meters_columns()
# ===========================================================================

def test_runner_has_single_canonical_sync_ai_usage_meters_function_definition():
    runner_src = RUNNER_PY.read_text(encoding="utf-8")
    occurrences = re.findall(
        r"CREATE\s+OR\s+REPLACE\s+FUNCTION\s+sync_ai_usage_meters_columns\s*\(\s*\)",
        runner_src,
        re.IGNORECASE,
    )
    assert len(occurrences) == 1, (
        f"runner.py chỉ được phép chứa đúng 1 định nghĩa sync_ai_usage_meters_columns(), tìm thấy {len(occurrences)}"
    )

    norm = lambda s: re.sub(r"\s+", " ", s.strip()).upper()
    mig12_text = MIGRATION_012.read_text(encoding="utf-8")
    start = mig12_text.index("CREATE OR REPLACE FUNCTION sync_ai_usage_meters_columns()")
    end = mig12_text.index("$$ LANGUAGE plpgsql;", start) + len("$$ LANGUAGE plpgsql;")
    assert norm(runner._SYNC_AI_USAGE_METERS_FUNCTION_SQL_012) == norm(mig12_text[start:end])


def test_runner_creates_all_4_wp02_ingestion_tables_on_sqlite_and_pg_path(tmp_path: Path):
    # 4a. Kiểm tra đường dẫn PostgreSQL phát đủ CREATE TABLE IF NOT EXISTS cho 4 bảng WP-02
    executed_sql: list[str] = []

    class _FakePGConn:
        async def execute(self, stmt, *a, **kw):
            executed_sql.append(str(stmt))
            return SimpleNamespace(scalar=lambda: 0, fetchall=lambda: [])

        async def run_sync(self, fn, *a, **kw):
            return None

    class _FakePGEngine:
        dialect = SimpleNamespace(name="postgresql")

        @asynccontextmanager
        async def begin(self):
            yield _FakePGConn()

    asyncio.run(runner.run_migrations(_FakePGEngine()))
    joined_pg_sql = "\n".join(executed_sql)
    for tbl in WP02_INGESTION_TABLES:
        assert re.search(
            rf"CREATE\s+TABLE\s+IF\s+NOT\s+EXISTS\s+{tbl}\b",
            joined_pg_sql,
            re.IGNORECASE,
        ), f"runner.py (PostgreSQL) thiếu CREATE TABLE IF NOT EXISTS {tbl}"

    # 4b. Kiểm tra trên SQLite async engine (chạy 2 lần idempotent)
    async def _check_sqlite() -> set[str]:
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        try:
            await runner.run_migrations(engine)
            await runner.run_migrations(engine)
            async with engine.connect() as conn:
                tables = await conn.run_sync(lambda sc: set(sa_inspect(sc).get_table_names()))
                return tables
        finally:
            await engine.dispose()

    sqlite_tables = asyncio.run(_check_sqlite())
    assert WP02_INGESTION_TABLES <= sqlite_tables, (
        f"runner.py (SQLite) thiếu bảng WP-02: {WP02_INGESTION_TABLES - sqlite_tables}"
    )

    # 4c. Kiểm tra chạy runner.py hoàn toàn độc lập bằng subprocess `python -m migrations.runner`
    standalone_db = tmp_path / "standalone_runner.sqlite3"
    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite+aiosqlite:///{standalone_db.as_posix()}"
    proc = subprocess.run(
        [sys.executable, "-m", "migrations.runner"],
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
    )
    assert proc.returncode == 0, f"Chạy standalone migrations.runner lỗi:\n{proc.stdout}\n{proc.stderr}"

    with sqlite3.connect(standalone_db) as conn:
        rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        standalone_tables = {r[0] for r in rows}
    assert WP02_INGESTION_TABLES <= standalone_tables, (
        f"Standalone runner.py thiếu bảng WP-02: {WP02_INGESTION_TABLES - standalone_tables}"
    )


# ===========================================================================
# 5. Xác nhận xóa sạch cây Alembic cũ & kiểm tra định dạng LF cho file .sql
# ===========================================================================

def test_obsolete_alembic_removed():
    assert not (BACKEND_DIR / "alembic.ini").exists(), "backend/alembic.ini phải được xóa"
    assert not (BACKEND_DIR / "alembic").exists(), "Thư mục backend/alembic/ phải được xóa"


def test_all_database_and_migration_sql_files_use_pure_lf():
    sql_files = list((REPO_ROOT / "docs" / "database").glob("*.sql")) + list(
        (BACKEND_DIR / "migrations").glob("*.sql")
    )
    assert len(sql_files) >= 14
    for sql_file in sql_files:
        raw = sql_file.read_bytes()
        assert b"\r" not in raw, f"File SQL {sql_file.relative_to(REPO_ROOT)} chứa CR/CRLF, phải thuần LF"
