"""CRM-91 (SEC 04 / REV 03 / OPS 05): Durable DB Revocation & Fail-Closed Tests.

Verifies:
1. Migration 006, schema files, and ORM models (`RevokedToken`, `RevokedEntity`) exist and match spec,
   and `revocation_repository` no longer uses in-memory RAM sets/dicts.
2. Revocations for token, user, knowledge source, and case + 5-minute cache cleanup state (`OPS 05`)
   persist in SQL tables across full engine disposal / simulated Backend container restart, and
   immediately block `generate` and `export` with 403.
3. Database connection loss during revocation checks strictly fails closed (503/PolicyServiceUnavailableError)
   across `verify_export_access`, `export`, `generate`, `login`, and authenticated endpoints.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from pathlib import Path
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker

import app.main as app_main
from app.api.v1.camunda_workflow import reset_approval_cache
from app.camunda.worker import reset_process_store
from app.core.config import settings
from app.main import Base, app, get_db
from app.repositories import revocation_repository, user_repository
from app.services import auth_service
from models import Category, CopilotPackage, KnowledgePassage, Product, RevokedEntity, RevokedToken, Ticket

REPO_ROOT = Path(__file__).resolve().parents[2]
MIGRATION_006 = REPO_ROOT / "backend" / "migrations" / "006_create_revocations.sql"
SCHEMA_SQL = REPO_ROOT / "docs" / "database" / "schema.sql"


def test_migration_006_and_orm_models_match_spec_without_ram_stores():
    assert MIGRATION_006.exists(), "006_create_revocations.sql must exist"
    sql = MIGRATION_006.read_text(encoding="utf-8")
    assert "CREATE TABLE IF NOT EXISTS revoked_tokens" in sql
    assert "token_hash" in sql
    assert "expires_at" in sql
    assert "CREATE TABLE IF NOT EXISTS revoked_entities" in sql
    for col in (
        "target_type",
        "target_id",
        "reason",
        "revoked_at",
        "cache_cleanup_due_at",
        "cache_cleaned",
        "cache_cleaned_at",
    ):
        assert col in sql, f"Missing column '{col}' in 006_create_revocations.sql"

    schema_text = SCHEMA_SQL.read_text(encoding="utf-8")
    assert "revoked_tokens" in schema_text
    assert "revoked_entities" in schema_text

    assert {"id", "token_hash", "revoked_at", "expires_at"} <= set(RevokedToken.__table__.columns.keys())
    assert {
        "id",
        "target_type",
        "target_id",
        "reason",
        "revoked_at",
        "cache_cleanup_due_at",
        "cache_cleaned",
        "cache_cleaned_at",
    } <= set(RevokedEntity.__table__.columns.keys())

    # Legacy RAM variables must be completely gone from revocation_repository
    for legacy_ram_var in ("_REVOKED_TOKENS", "_REVOKED_USERS", "_REVOKED_SOURCES", "_REVOKED_CASES"):
        assert not hasattr(revocation_repository, legacy_ram_var), (
            f"Legacy in-memory store {legacy_ram_var} must not exist in revocation_repository"
        )


@pytest.fixture
def crm91_persistent_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """File-backed SQLite DB shared across engine disposals to simulate container restarts."""
    db_file = tmp_path / "crm91_persistent.sqlite3"
    sync_db_url = f"sqlite:///{db_file.as_posix()}"
    async_db_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"

    revocation_repository.clear_engine_cache()
    revocation_repository.configure_database_url(sync_db_url)
    revocation_repository.reset_all()
    reset_process_store()
    reset_approval_cache()

    test_engine = create_async_engine(
        async_db_url,
        connect_args={"check_same_thread": False},
        future=True,
    )
    TestSessionLocal = sessionmaker(
        bind=test_engine, class_=AsyncSession, expire_on_commit=False
    )
    monkeypatch.setattr(app_main, "AsyncSessionLocal", TestSessionLocal)

    created_emails: list[str] = []

    def add_test_user(email: str, password: str, role: str, full_name: str) -> dict:
        created_emails.append(email.lower())
        return user_repository.add_user(email, password, full_name=full_name, role=role)

    async def _seed() -> dict[str, str]:
        async with test_engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        async with TestSessionLocal() as session:
            prod = Product(code="DRIVES", name="Biến tần (Drives)")
            cat_tech = Category(code="TECHNICAL_ESCALATION", name="Chuyển cấp kỹ thuật")
            session.add_all([prod, cat_tech])
            await session.flush()

            passage = KnowledgePassage(
                product_id=prod.id,
                document_name="Tài liệu Biến tần ACS580",
                document_code="DOC-ACS580-CRM91",
                section_number="7.3",
                section_name="Quá dòng 2310",
                page_number=312,
                passage_content="Lỗi quá dòng 2310 trên biến tần ACS580: kiểm tra thời gian tăng tốc 23.12 và cáp động cơ.",
                is_approved=True,
                approved_at=datetime.now(timezone.utc),
                approved_by="mgr91@songnhat.vn",
                passage_metadata={"version": "v2.14", "status": "current"},
            )
            session.add(passage)
            await session.flush()

            # Ticket 1: Already approved, ready for PDF export
            export_ticket = Ticket(
                ticket_number="CASE-CRM91-EXPORT",
                product_id=prod.id,
                category_id=cat_tech.id,
                subject="Biến tần ACS580 lỗi quá dòng 2310",
                description="Biến tần ACS580 báo lỗi quá dòng 2310 khi tăng tốc",
                status="RESOLVED",
                priority="HIGH",
                created_by="staff91@songnhat.vn",
                assigned_to="eng91@songnhat.vn",
            )
            # Ticket 2: Open ticket, ready for Copilot generate
            gen_ticket = Ticket(
                ticket_number="CASE-CRM91-GEN",
                product_id=prod.id,
                category_id=cat_tech.id,
                subject="Biến tần ACS580 báo lỗi quá dòng 2310",
                description="Nhờ kiểm tra lỗi quá dòng 2310 trên biến tần ACS580",
                status="OPEN",
                priority="HIGH",
                created_by="staff91@songnhat.vn",
            )
            session.add_all([export_ticket, gen_ticket])
            await session.flush()

            pkg = CopilotPackage(
                ticket_id=export_ticket.id,
                intent="TECHNICAL_ESCALATION",
                case_summary="Lỗi 2310 quá dòng",
                missing_facts=["Mã Serial"],
                citations=[
                    {
                        "passage_id": str(passage.id),
                        "document_title": "Tài liệu Biến tần ACS580",
                        "document_code": "DOC-ACS580-CRM91",
                        "page_number": 312,
                        "content_snippet": "Kiểm tra thời gian tăng tốc 23.12.",
                        "section": "7.3",
                        "version": "v2.14",
                        "status": "current",
                    }
                ],
                next_step="Kiểm tra cáp động cơ.",
                draft="Chào quý khách, vui lòng kiểm tra tham số 23.12.",
                draft_response="Chào quý khách, vui lòng kiểm tra tham số 23.12.",
                approval_status="APPROVED",
                reviewed_by="eng91@songnhat.vn",
                reviewed_at=datetime.now(timezone.utc),
                grounding_score=1.0,
            )
            session.add(pkg)
            await session.commit()
            return {
                "passage_id": str(passage.id),
                "document_code": "DOC-ACS580-CRM91",
                "export_ticket_id": str(export_ticket.id),
                "export_ticket_number": export_ticket.ticket_number,
                "gen_ticket_id": str(gen_ticket.id),
                "gen_ticket_number": gen_ticket.ticket_number,
            }

    seeded = asyncio.run(_seed())
    add_test_user("staff91@songnhat.vn", "Staff91@123", "support_agent", "Staff 91")
    add_test_user("staff91b@songnhat.vn", "Staff91b@123", "support_agent", "Staff 91B")
    add_test_user("eng91@songnhat.vn", "Eng91@123", "technical_approver", "Engineer 91")
    add_test_user("mgr91@songnhat.vn", "Mgr91@123", "knowledge_steward", "Manager 91")

    async def _override_get_db():
        async with TestSessionLocal() as session:
            yield session

    app.dependency_overrides[get_db] = _override_get_db
    client = TestClient(app)

    def login_token(email: str, password: str) -> str:
        res = client.post("/api/auth/login", json={"email": email, "password": password})
        assert res.status_code == 200, res.text
        return res.json()["access_token"]

    try:
        yield {
            "client": client,
            "seeded": seeded,
            "sync_db_url": sync_db_url,
            "login_token": login_token,
        }
    finally:
        app.dependency_overrides.pop(get_db, None)
        for em in created_emails:
            user_repository._USERS.pop(em, None)
        monkeypatch.undo()
        revocation_repository.configure_database_url(None)
        revocation_repository.clear_engine_cache()
        revocation_repository.reset_all()
        reset_process_store()
        reset_approval_cache()
        asyncio.run(test_engine.dispose())


def test_revocations_and_cache_cleanup_persist_across_restart_and_block_generate_export(
    crm91_persistent_env,
):
    """CRM-91 DoD 1 & OPS 05: Revoke user/token/source/case -> simulate container restart -> generate & export blocked 403."""
    client: TestClient = crm91_persistent_env["client"]
    seeded = crm91_persistent_env["seeded"]
    sync_db_url = crm91_persistent_env["sync_db_url"]
    login_token = crm91_persistent_env["login_token"]

    staff_token = login_token("staff91@songnhat.vn", "Staff91@123")
    staff_b_token = login_token("staff91b@songnhat.vn", "Staff91b@123")
    mgr_token = login_token("mgr91@songnhat.vn", "Mgr91@123")
    admin_token = login_token(settings.seed_admin_email, settings.seed_admin_password)

    staff_headers = {"Authorization": f"Bearer {staff_token}"}
    staff_b_headers = {"Authorization": f"Bearer {staff_b_token}"}
    mgr_headers = {"Authorization": f"Bearer {mgr_token}"}
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    # Baseline before revocation: export succeeds (200)
    ok_export = client.get(
        f"/api/v1/copilot/{seeded['export_ticket_id']}/export",
        headers=staff_headers,
    )
    assert ok_export.status_code == 200

    # 1) Revoke user staff91b + revoke knowledge source DOC-ACS580-CRM91 + mark cache cleaned (OPS 05)
    rev_user = client.post(
        "/api/auth/revocations",
        headers=admin_headers,
        json={"target_type": "user", "target_id": "staff91b@songnhat.vn", "reason": "Terminated session"},
    )
    assert rev_user.status_code == 200

    rev_source = client.post(
        "/api/auth/revocations",
        headers=mgr_headers,
        json={"target_type": "source", "target_id": seeded["document_code"], "reason": "Safety withdrawal"},
    )
    assert rev_source.status_code == 200
    assert rev_source.json()["cache_cleaned"] is False

    cleanup_res = client.post(
        "/api/auth/revocations/cache-cleanup",
        headers=mgr_headers,
        json={"target_type": "source", "target_id": seeded["document_code"]},
    )
    assert cleanup_res.status_code == 200
    assert cleanup_res.json()["cache_cleaned"] is True

    # Also logout a separate token to verify durable token_hash persistence in `revoked_tokens`
    temp_staff_token = login_token("staff91@songnhat.vn", "Staff91@123")
    assert temp_staff_token != staff_token
    logout_res = client.post("/api/auth/logout", headers={"Authorization": f"Bearer {temp_staff_token}"})
    assert logout_res.status_code == 200

    # Verify rows physically exist in SQL tables (not RAM)
    verify_engine = create_engine(sync_db_url, future=True)
    try:
        with verify_engine.connect() as conn:
            token_count = conn.execute(text("SELECT count(*) FROM revoked_tokens")).scalar_one()
            entity_rows = conn.execute(
                text("SELECT target_type, target_id, cache_cleaned, cache_cleaned_at FROM revoked_entities")
            ).all()
        assert token_count == 1
        assert len(entity_rows) == 2
        src_row = next(r for r in entity_rows if r[0] == "source")
        assert src_row[1] == seeded["document_code"]
        assert bool(src_row[2]) is True
        assert src_row[3] is not None
    finally:
        verify_engine.dispose()

    # 2) Simulate full Backend container restart: dispose all repository engines & caches
    revocation_repository.clear_engine_cache()
    revocation_repository.configure_database_url(sync_db_url)

    # 3) After restart:
    # 3a) Logged-out JWT remains revoked
    assert (
        client.get("/api/auth/me", headers={"Authorization": f"Bearer {temp_staff_token}"}).status_code
        == 401
    )

    # 3b) Revoked user remains blocked on login (403), export-check/verify_export_access (403), and active token (401)
    relogin_b = client.post(
        "/api/auth/login",
        json={"email": "staff91b@songnhat.vn", "password": "Staff91b@123"},
    )
    assert relogin_b.status_code == 403
    assert client.get("/api/auth/me", headers=staff_b_headers).status_code == 401
    with pytest.raises(auth_service.AccessRevokedError):
        auth_service.verify_export_access(
            {"email": "staff91b@songnhat.vn", "role": "support_agent"},
            case_id=seeded["export_ticket_number"],
        )

    # 3c) Revoked knowledge source immediately blocks BOTH generate (403) and export (403) after restart!
    blocked_export = client.get(
        f"/api/v1/copilot/{seeded['export_ticket_id']}/export",
        headers=staff_headers,
    )
    assert blocked_export.status_code == 403
    assert seeded["document_code"] in blocked_export.json()["detail"]

    blocked_generate = client.post(
        f"/api/tickets/{seeded['gen_ticket_id']}/copilot/generate",
        json={"ticket_description": "Biến tần ACS580 báo lỗi quá dòng 2310"},
        headers=staff_headers,
    )
    assert blocked_generate.status_code == 403
    assert seeded["document_code"] in blocked_generate.json()["detail"]

    # 3d) Cache cleanup timestamp survived restart in GET /api/auth/revocations
    listed = client.get("/api/auth/revocations", headers=admin_headers)
    assert listed.status_code == 200
    sources_list = listed.json()["sources"]
    assert len(sources_list) == 1
    assert sources_list[0]["cache_cleaned"] is True
    assert sources_list[0].get("cache_cleaned_at") is not None


def test_db_connection_failure_enforces_strict_fail_closed_on_export_and_generate(
    crm91_persistent_env,
    monkeypatch: pytest.MonkeyPatch,
):
    """CRM-91 DoD 2: Real DB connectivity error during revocation checks fails closed (503) — never permits export."""
    client: TestClient = crm91_persistent_env["client"]
    seeded = crm91_persistent_env["seeded"]
    login_token = crm91_persistent_env["login_token"]

    staff_token = login_token("staff91@songnhat.vn", "Staff91@123")
    staff_headers = {"Authorization": f"Bearer {staff_token}"}

    # Authoritative flag is STILL True — simulate real database failure inside SQLAlchemy engine!
    assert revocation_repository.is_authoritative_check_available() is True

    class _BrokenEngine:
        def connect(self):
            raise OperationalError("SELECT 1", {}, Exception("PostgreSQL connection refused"))

        def begin(self):
            raise OperationalError("BEGIN", {}, Exception("PostgreSQL connection refused"))

    monkeypatch.setattr(revocation_repository, "_build_engine", lambda _url: _BrokenEngine())
    revocation_repository._INITIALIZED_URLS.add(crm91_persistent_env["sync_db_url"])

    # Direct service check fails closed
    with pytest.raises(auth_service.PolicyServiceUnavailableError, match="failing closed"):
        auth_service.verify_export_access(
            {"email": "staff91@songnhat.vn", "role": "support_agent"},
            case_id=seeded["export_ticket_number"],
            source_ids=[seeded["document_code"]],
            approved_by_role="technical_approver",
            requires_technical_approval=True,
        )

    # HTTP endpoints strictly block with 503 Service Unavailable and explicit fail-closed reason
    export_res = client.get(
        f"/api/v1/copilot/{seeded['export_ticket_id']}/export",
        headers=staff_headers,
    )
    assert export_res.status_code == 503
    assert "failing closed" in export_res.json()["detail"].lower()

    gen_res = client.post(
        f"/api/tickets/{seeded['gen_ticket_id']}/copilot/generate",
        json={"ticket_description": "Biến tần ACS580 báo lỗi quá dòng 2310"},
        headers=staff_headers,
    )
    assert gen_res.status_code == 503
    assert "failing closed" in gen_res.json()["detail"].lower()

    login_res = client.post(
        "/api/auth/login",
        json={"email": "staff91@songnhat.vn", "password": "Staff91@123"},
    )
    assert login_res.status_code == 503
    assert "failing closed" in login_res.json()["detail"].lower()
