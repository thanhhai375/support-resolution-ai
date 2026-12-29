"""CRM-147: Backend Security, DEMO-05/06, RBAC Deletion/Ingestion & REV 02/05/07 Verification Suite.

Covers every technical requirement and DoD of CRM-147:
  1. DEMO-05 & REV 07: Manual hazard escalation on PATCH /api/tickets/{id} auto-assigns active duty
     engineer, routes Camunda triage process, persists `procedural_metadata.emergency_escalation` in
     `copilot_packages` + `_APPROVAL_CACHE`, invalidates active approvals, and blocks PDF export.
  2. DEMO-06 & SEC 04: POST /api/auth/revocations immediately evicts `_APPROVAL_CACHE` (user/case/source)
     while keeping immediate `cache_cleaned=False`, and automatic sweeper (< 5 min) sets `cache_cleaned=True`
     with `cache_cleaned_at` (while POST /api/auth/revocations/cache-cleanup remains idempotent 200).
  3. RBAC & Security (SEC 01 / SEC 04 / SUP 06):
     - /api/v1/deletion-ledger works for real ADMIN (`administrator`) & MANAGER (`knowledge_steward`)
       and persists durably to SQL `deletion_ledgers` (not RAM `_LEDGER_STORE`).
     - /api/v1/ingestion/* enforces RBAC, accepts `approved_customer_product_links.csv`, and tombstoning
       a knowledge passage revokes the source and invalidates citing approvals.
     - Uniform revocation & fail-closed HTTP 503 on POST /api/copilot/analyze, GET /api/v1/copilot/{id}/approval,
       GET /api/knowledge/passages (& unapproved passage block on GET /passages/{id}), GET /api/v1/dashboard/summary.
     - STAFF & ENGINEER blocked (403) from setting `approved_commercial_decision` on POST/PATCH /api/tickets.
  4. REV 02 / REV 05 / OPS 06 / OPS 07 & Duplicate Route Cleanup:
     - Technical draft approval locked strictly to ENGINEER (`technical_approver`), eliminating MANAGER 403 export deadlock.
     - Draft approval does NOT auto-set `ticket.status = "RESOLVED"` (REV 05).
     - `_public_text()` & exported PDF strip `[snippet_id:...]` internal whitelist header tags.
     - `ticket_repository.DEFAULT_MONTHLY_COST_CAP_VND == 800_000.0` matches `copilot_engine.py`.
     - `/api/copilot/budget` & `/kpi` restricted to MANAGER/ADMIN; duplicate routes removed.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
import uuid

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

import app.main as app_main
from app.api.v1.camunda_workflow import _APPROVAL_CACHE, _public_text, reset_approval_cache
from app.camunda.worker import reset_process_store
from app.core.security import hash_password
from app.main import Base, app, get_db
from app.repositories import copilot_repository, revocation_repository, ticket_repository, user_repository
from app.services import auth_service, copilot_engine
from app.services.deletion_ledger_service import _LEDGER_STORE, reset_ledger
from app.services.procedural_whitelist import PROCEDURAL_WHITELIST, build_procedural_metadata, render_whitelisted_procedure
from models import (
    Category,
    CopilotPackage,
    DeletionLedger,
    KnowledgePassage,
    Product,
    Ticket,
    User,
    UserRole,
)


@pytest.fixture()
def crm147_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "crm147_test.sqlite3"
    sync_url = f"sqlite:///{db_file.as_posix()}"
    async_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"

    monkeypatch.setenv("DATABASE_URL", async_url)
    monkeypatch.setenv("CAMUNDA_URL", "http://camunda.invalid:9")
    monkeypatch.setenv("GEMINI_API_KEY", "")

    revocation_repository.clear_engine_cache()
    revocation_repository.configure_database_url(sync_url)
    revocation_repository.reset_all()
    copilot_repository.clear_engine_cache()
    copilot_repository.configure_database_url(sync_url)
    copilot_repository.reset_telemetry_counters()
    reset_process_store()
    reset_approval_cache()
    reset_ledger()

    test_engine = create_async_engine(async_url, future=True)
    session_factory = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    monkeypatch.setattr(app_main, "AsyncSessionLocal", session_factory)

    users_spec = [
        ("staff147@songnhat.vn", "Staff147@123", UserRole.STAFF, "Staff 147"),
        ("eng147@songnhat.vn", "Eng147@123", UserRole.ENGINEER, "Engineer 147"),
        ("mgr147@songnhat.vn", "Mgr147@123", UserRole.MANAGER, "Manager 147"),
        ("admin147@songnhat.vn", "Admin147@123", UserRole.ADMIN, "Admin 147"),
    ]
    created_emails: list[str] = []

    async def _init_and_seed() -> dict[str, str]:
        async with test_engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        async with session_factory() as session:
            for email, raw_pw, role_enum, full_name in users_spec:
                session.add(
                    User(
                        email=email,
                        hashed_password=hash_password(raw_pw),
                        full_name=full_name,
                        role=role_enum,
                        is_active=True,
                    )
                )
                user_repository.add_user(
                    email,
                    raw_pw,
                    full_name=full_name,
                    role=auth_service.DB_TO_AUTH_ROLE[role_enum.value],
                )
                created_emails.append(email.lower())

            drives = Product(code="DRIVES", name="Biến tần (Drives)")
            motors = Product(code="MOTORS", name="Động cơ (Motors)")
            cat_tech = Category(code="TECHNICAL_ESCALATION", name="Chuyển cấp kỹ thuật")
            cat_doc = Category(code="DOCUMENT_REQUEST", name="Yêu cầu tài liệu")
            session.add_all([drives, motors, cat_tech, cat_doc])
            await session.flush()

            now = datetime.now(timezone.utc)
            kp_approved = KnowledgePassage(
                product_id=drives.id,
                document_name="Hướng dẫn vận hành biến tần SD700",
                document_code="SD700-CRM147-01",
                section_number="5.1",
                section_name="Bảo vệ quá dòng E001",
                page_number=62,
                passage_content="Lỗi OC E001 trên biến tần SD700: kiểm tra tải cơ khí và giới hạn dòng P3.05.",
                is_approved=True,
                approved_at=now,
                approved_by="mgr147@songnhat.vn",
                passage_metadata={
                    "passage_key": "PKG-CRM147-01",
                    "version": "v3.0",
                    "revision": "Rev 4",
                    "status": "current",
                },
            )
            kp_unapproved = KnowledgePassage(
                product_id=drives.id,
                document_name="Bản nháp nội bộ chưa duyệt SD700",
                document_code="DRAFT-CRM147-99",
                section_number="1.0",
                section_name="Ghi chú thử nghiệm",
                page_number=3,
                passage_content="Nội dung nháp chưa phê duyệt - cấm truy xuất.",
                is_approved=False,
                approved_at=None,
                passage_metadata={"version": "v0.1-draft", "status": "draft"},
            )
            session.add_all([kp_approved, kp_unapproved])
            await session.commit()
            return {
                "drives_id": str(drives.id),
                "cat_tech_id": str(cat_tech.id),
                "approved_passage_id": str(kp_approved.id),
                "approved_doc_code": "SD700-CRM147-01",
                "approved_passage_key": "PKG-CRM147-01",
                "unapproved_passage_id": str(kp_unapproved.id),
            }

    seeded = asyncio.run(_init_and_seed())

    async def _override_get_db():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = _override_get_db
    client = TestClient(app)

    def login_headers(email: str, password: str) -> dict[str, str]:
        res = client.post("/api/auth/login", json={"email": email, "password": password})
        assert res.status_code == 200, res.text
        return {"Authorization": f"Bearer {res.json()['access_token']}"}

    headers = {
        "staff": login_headers("staff147@songnhat.vn", "Staff147@123"),
        "engineer": login_headers("eng147@songnhat.vn", "Eng147@123"),
        "manager": login_headers("mgr147@songnhat.vn", "Mgr147@123"),
        "admin": login_headers("admin147@songnhat.vn", "Admin147@123"),
    }

    try:
        yield {
            "client": client,
            "headers": headers,
            "seeded": seeded,
            "session_factory": session_factory,
            "sync_url": sync_url,
        }
    finally:
        app.dependency_overrides.pop(get_db, None)
        for em in created_emails:
            user_repository._USERS.pop(em, None)
        revocation_repository.reset_all()
        revocation_repository.clear_engine_cache()
        revocation_repository.configure_database_url(None)
        copilot_repository.reset_telemetry_counters()
        copilot_repository.clear_engine_cache()
        copilot_repository.configure_database_url(None)
        reset_process_store()
        reset_approval_cache()
        reset_ledger()
        asyncio.run(test_engine.dispose())


# =============================================================================
# 1. DEMO-05 & REV 07: Manual Emergency Escalation, Camunda Routing & PDF Block
# =============================================================================
def test_1_demo05_manual_escalation_assigns_engineer_routes_camunda_invalidates_and_blocks_pdf(crm147_env):
    client: TestClient = crm147_env["client"]
    h = crm147_env["headers"]
    session_factory = crm147_env["session_factory"]

    # Scenario A: Ticket without prior Copilot package -> manual hazard escalation creates emergency metadata immediately
    t_no_pkg = client.post(
        "/api/tickets",
        headers=h["staff"],
        json={
            "title": "Tủ biến tần SD700 có mùi khét nhẹ",
            "description": "Khách báo ngửi thấy mùi khét ở tủ điều khiển biến tần SD700",
            "product_code": "DRIVES",
            "priority": "HIGH",
        },
    )
    assert t_no_pkg.status_code == 201
    tid_a = t_no_pkg.json()["id"]
    assert t_no_pkg.json()["assigned_to"] is None

    esc_a = client.patch(
        f"/api/tickets/{tid_a}",
        headers=h["staff"],
        json={
            "is_hazard_escalated": True,
            "hazard_reason": "Nhân viên yêu cầu chuyển cấp khẩn thủ công (DEMO-05).",
            "priority": "CRITICAL",
        },
    )
    assert esc_a.status_code == 200, esc_a.text
    esc_body = esc_a.json()
    assert esc_body["is_hazard_escalated"] is True
    assert esc_body["assigned_to"] in {"engineer@example.com", "eng147@songnhat.vn"}
    em_meta = esc_body["emergency_escalation"]
    for required_field in (
        "is_hazard_escalated",
        "process_instance_id",
        "triage_queue",
        "service_task_id",
        "handoff_target",
        "handoff_contact",
        "routed_at",
    ):
        assert em_meta.get(required_field), f"Missing {required_field} in emergency_escalation"
    assert em_meta["triage_queue"] == "EMERGENCY_SAFETY_ESCALATION"
    assert em_meta["service_task_id"] == "Task_HazardEscalation"
    assert em_meta["handoff_contact"] == esc_body["assigned_to"]

    # Cache & GET /approval immediately return procedural_metadata.emergency_escalation for Frontend
    assert tid_a in _APPROVAL_CACHE
    assert _APPROVAL_CACHE[tid_a]["procedural_metadata"]["emergency_escalation"]["process_instance_id"] == em_meta["process_instance_id"]
    app_state_a = client.get(f"/api/v1/copilot/{tid_a}/approval", headers=h["staff"])
    assert app_state_a.status_code == 200
    assert app_state_a.json()["procedural_metadata"]["emergency_escalation"]["triage_queue"] == "EMERGENCY_SAFETY_ESCALATION"
    assert app_state_a.json()["can_export"] is False

    # Scenario B: Already APPROVED ticket -> manual hazard escalation auto-invalidates approval & blocks PDF export
    t_approved = client.post(
        "/api/tickets",
        headers=h["staff"],
        json={
            "title": "Biến tần SD700 báo lỗi E001",
            "description": "Biến tần SD700 báo lỗi OC E001 khi chạy tải",
            "product_code": "DRIVES",
            "intended_recipient": "customer-d05@factory.vn",
        },
    )
    tid_b = t_approved.json()["id"]
    gen_b = client.post(f"/api/tickets/{tid_b}/copilot/generate", headers=h["staff"])
    assert gen_b.status_code == 200
    app_b = client.patch(f"/api/v1/copilot/{tid_b}/approve", headers=h["engineer"], json={"approved_by": "eng147@songnhat.vn"})
    assert app_b.status_code == 200
    assert client.get(f"/api/v1/copilot/{tid_b}/export", headers=h["staff"]).status_code == 200

    esc_b = client.patch(
        f"/api/tickets/{tid_b}",
        headers=h["staff"],
        json={"is_hazard_escalated": True, "hazard_reason": "Phát hiện tia lửa điện tại domino nguồn"},
    )
    assert esc_b.status_code == 200
    state_b = client.get(f"/api/v1/copilot/{tid_b}/approval", headers=h["staff"]).json()
    assert state_b["invalidation_reason"] and "REV 07" in state_b["invalidation_reason"]
    assert state_b["can_export"] is False

    blocked_pdf = client.get(f"/api/v1/copilot/{tid_b}/export", headers=h["staff"])
    assert blocked_pdf.status_code in (403, 409)
    assert not blocked_pdf.content.startswith(b"%PDF")

    # Even if DB invalidation_reason were cleared manually, ticket.is_hazard_escalated still blocks export!
    async def _clear_inv_reason():
        async with session_factory() as session:
            pkg = await ticket_repository.get_latest_package_for_ticket(session, uuid.UUID(tid_b))
            pkg.invalidation_reason = None
            await session.commit()

    asyncio.run(_clear_inv_reason())
    still_blocked = client.get(f"/api/v1/copilot/{tid_b}/export", headers=h["staff"])
    assert still_blocked.status_code == 409
    assert "is_hazard_escalated" in still_blocked.json()["detail"]


# =============================================================================
# 2. DEMO-06 & SEC 04: Immediate _APPROVAL_CACHE Eviction & < 5 Min Auto Sweep
# =============================================================================
def test_2_demo06_revocation_immediately_evicts_cache_and_auto_sweeps_under_5_minutes(
    crm147_env, monkeypatch: pytest.MonkeyPatch
):
    client: TestClient = crm147_env["client"]
    h = crm147_env["headers"]

    _APPROVAL_CACHE["case-demo06"] = {
        "ticket_id": "case-demo06",
        "approved_by": "eng-temp@songnhat.vn",
        "citations": [{"document_code": "DOC-DEMO06-SRC"}],
        "source_versions": {"DOC-DEMO06-SRC": "v1.0"},
    }
    _APPROVAL_CACHE["source-demo06"] = {
        "ticket_id": "source-demo06",
        "citations": [{"document_code": "DOC-DEMO06-SRC"}],
    }
    _APPROVAL_CACHE["user-demo06"] = {
        "ticket_id": "user-demo06",
        "approved_by": "revoked-user@songnhat.vn",
    }

    # Keep immediate POST response cache_cleaned == False (OPS 05 compatibility) while evicting _APPROVAL_CACHE immediately
    monkeypatch.setenv("REVOCATION_CACHE_CLEANUP_DELAY_SECONDS", "60")
    rev_src = client.post(
        "/api/auth/revocations",
        headers=h["manager"],
        json={"target_type": "source", "target_id": "DOC-DEMO06-SRC", "reason": "DEMO-06 source withdrawal"},
    )
    assert rev_src.status_code == 200
    assert rev_src.json()["cache_cleaned"] is False
    assert "case-demo06" not in _APPROVAL_CACHE
    assert "source-demo06" not in _APPROVAL_CACHE

    rev_usr = client.post(
        "/api/auth/revocations",
        headers=h["admin"],
        json={"target_type": "user", "target_id": "revoked-user@songnhat.vn", "reason": "DEMO-06 user lock"},
    )
    assert rev_usr.status_code == 200
    assert rev_usr.json()["cache_cleaned"] is False
    assert "user-demo06" not in _APPROVAL_CACHE

    # Now allow auto-sweep threshold (0s) -> GET /api/auth/revocations automatically records cache_cleaned=True + cache_cleaned_at
    monkeypatch.setenv("REVOCATION_CACHE_CLEANUP_DELAY_SECONDS", "0")
    listed = client.get("/api/auth/revocations", headers=h["admin"])
    assert listed.status_code == 200
    src_entry = next(x for x in listed.json()["sources"] if x["target_id"] == "DOC-DEMO06-SRC")
    usr_entry = next(x for x in listed.json()["users"] if x["target_id"] == "revoked-user@songnhat.vn")
    assert src_entry["cache_cleaned"] is True and src_entry.get("cache_cleaned_at")
    assert usr_entry["cache_cleaned"] is True and usr_entry.get("cache_cleaned_at")

    # POST /api/auth/revocations/cache-cleanup remains idempotent HTTP 200 and preserves original cache_cleaned_at
    orig_ts = src_entry["cache_cleaned_at"]
    idem = client.post(
        "/api/auth/revocations/cache-cleanup",
        headers=h["manager"],
        json={"target_type": "source", "target_id": "DOC-DEMO06-SRC"},
    )
    assert idem.status_code == 200
    assert idem.json()["cache_cleaned"] is True
    listed_again = client.get("/api/auth/revocations", headers=h["admin"]).json()
    src_again = next(x for x in listed_again["sources"] if x["target_id"] == "DOC-DEMO06-SRC")
    assert src_again["cache_cleaned_at"] == orig_ts


# =============================================================================
# 3. RBAC Deletion Ledger (Real ADMIN + DB Persistence) & Ingestion RBAC/CSV/Tombstone
# =============================================================================
def test_3_deletion_ledger_real_admin_db_persistence_and_ingestion_rbac_tombstone(crm147_env):
    client: TestClient = crm147_env["client"]
    h = crm147_env["headers"]
    seeded = crm147_env["seeded"]
    session_factory = crm147_env["session_factory"]

    # 3a) Deletion Ledger: unauth -> 401, STAFF & ENGINEER -> 403, real ADMIN (`administrator`) -> 201 persisted in SQL DB
    ledger_payload = {
        "entity_type": "DOCUMENT",
        "entity_id": "DOC-LEDGER-147",
        "action": "WITHDRAW",
        "reason": "Thu hồi tài liệu kỹ thuật sai thông số dòng định mức",
        "audit_metadata": {"jira": "CRM-147"},
    }
    assert client.post("/api/v1/deletion-ledger", json=ledger_payload).status_code == 401
    assert client.post("/api/v1/deletion-ledger", headers=h["staff"], json=ledger_payload).status_code == 403
    assert client.post("/api/v1/deletion-ledger", headers=h["engineer"], json=ledger_payload).status_code == 403

    created = client.post("/api/v1/deletion-ledger", headers=h["admin"], json=ledger_payload)
    assert created.status_code == 201, created.text
    c_body = created.json()
    assert c_body["status"] == "COMPLETED"
    assert c_body["sla_met"] is True
    assert _LEDGER_STORE == {}, "API must persist to SQL DB, not in-memory _LEDGER_STORE"

    async def _verify_db_ledger_row(row_id: str) -> DeletionLedger | None:
        async with session_factory() as session:
            return await session.get(DeletionLedger, uuid.UUID(row_id))

    db_row = asyncio.run(_verify_db_ledger_row(c_body["id"]))
    assert db_row is not None
    assert db_row.entity_id == "DOC-LEDGER-147"
    assert revocation_repository.is_source_revoked("DOC-LEDGER-147") is True

    # MANAGER can also list and fetch the DB-persisted deletion ledger entry
    list_res = client.get("/api/v1/deletion-ledger", headers=h["manager"])
    assert list_res.status_code == 200
    assert any(item["id"] == c_body["id"] for item in list_res.json())
    detail_res = client.get(f"/api/v1/deletion-ledger/{c_body['id']}", headers=h["admin"])
    assert detail_res.status_code == 200
    assert detail_res.json()["entity_id"] == "DOC-LEDGER-147"

    # 3b) Ingestion RBAC + `approved_customer_product_links.csv` support + passage tombstone invalidation
    links_csv = (
        "link_id,account_key,product_code,serial_number,link_status,"
        "confidence_score,link_source,confirmed_by,confirmed_at,conflict_note,"
        "batch_id,record_version,owner,access_label,permitted_audience\n"
        "LNK-147-01,ACC-147,DRIVES,SN-147,approved,1.0,crm_registration,"
        "knowledge_steward,2026-12-20T08:00:00+07:00,,BATCH-147,1,knowledge_steward,INTERNAL,knowledge_steward\n"
    ).encode("utf-8")

    assert (
        client.post(
            "/api/v1/ingestion/upload",
            files={"file": ("approved_customer_product_links.csv", links_csv, "text/csv")},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/v1/ingestion/upload",
            headers=h["staff"],
            files={"file": ("approved_customer_product_links.csv", links_csv, "text/csv")},
        ).status_code
        == 403
    )
    assert (
        client.get(
            "/api/v1/ingestion/quarantine",
            headers=h["engineer"],
            params={"source_file": "approved_customer_product_links.csv"},
        ).status_code
        == 403
    )
    assert (
        client.get(
            "/api/v1/ingestion/stats",
            headers=h["staff"],
            params={"source_file": "approved_customer_product_links.csv"},
        ).status_code
        == 403
    )

    with patch("app.ingestion.db_writer._get_conn", return_value=None):
        up_ok = client.post(
            "/api/v1/ingestion/upload",
            headers=h["manager"],
            files={"file": ("approved_customer_product_links.csv", links_csv, "text/csv")},
            data={"import_type": "increment", "batch_id": "BATCH-RFP-LINKS-147"},
        )
    assert up_ok.status_code == 200, up_ok.text
    assert up_ok.json()["source_file"] == "approved_customer_product_links.csv"
    assert up_ok.json()["accepted"] == 1

    # Create an approved package citing `SD700-CRM147-01` (`PKG-CRM147-01`), then tombstone the passage
    t_res = client.post(
        "/api/tickets",
        headers=h["staff"],
        json={
            "title": "SD700 lỗi E001",
            "description": "Biến tần SD700 báo lỗi OC E001",
            "product_code": "DRIVES",
            "intended_recipient": "cust147@factory.vn",
        },
    )
    tid = t_res.json()["id"]
    assert client.post(f"/api/tickets/{tid}/copilot/generate", headers=h["staff"]).status_code == 200
    assert (
        client.patch(f"/api/v1/copilot/{tid}/approve", headers=h["engineer"], json={"approved_by": "eng147@songnhat.vn"}).status_code
        == 200
    )

    with patch("app.ingestion.db_writer._get_conn", return_value=None):
        tomb_denied = client.post(
            "/api/v1/ingestion/tombstone",
            headers=h["staff"],
            json={
                "source_file": "curated_knowledge_passages.csv",
                "source_key": seeded["approved_passage_key"],
                "reason": "Thu hồi đoạn trích theo DAT 02",
                "authorized_by": "mgr147@songnhat.vn",
                "batch_id": "BATCH-TOMB-147",
            },
        )
        assert tomb_denied.status_code == 403

        tomb_ok = client.post(
            "/api/v1/ingestion/tombstone",
            headers=h["manager"],
            json={
                "source_file": "curated_knowledge_passages.csv",
                "source_key": seeded["approved_passage_key"],
                "reason": "Thu hồi đoạn trích theo DAT 02",
                "authorized_by": "mgr147@songnhat.vn",
                "batch_id": "BATCH-TOMB-147",
            },
        )
    assert tomb_ok.status_code == 201, tomb_ok.text
    assert tomb_ok.json()["invalidated_approvals"] >= 1
    assert revocation_repository.is_source_revoked(seeded["approved_doc_code"]) is True
    assert client.get(f"/api/v1/copilot/{tid}/export", headers=h["staff"]).status_code == 403


# =============================================================================
# 4. Uniform Revocation, Fail-Closed 503, Knowledge Unapproved Block & SUP 06 RBAC
# =============================================================================
def test_4_uniform_revocation_fail_closed_503_knowledge_and_commercial_decision_rbac(
    crm147_env, monkeypatch: pytest.MonkeyPatch
):
    client: TestClient = crm147_env["client"]
    h = crm147_env["headers"]
    seeded = crm147_env["seeded"]

    # 4a) Unapproved passage blocked at GET /api/knowledge/passages/{id} (403) and ?is_approved=false for STAFF (403)
    assert (
        client.get(f"/api/knowledge/passages/{seeded['unapproved_passage_id']}", headers=h["staff"]).status_code
        == 403
    )
    assert (
        client.get("/api/knowledge/passages", params={"is_approved": "false"}, headers=h["staff"]).status_code
        == 403
    )

    # 4b) SUP 06 RBAC: STAFF & ENGINEER cannot send approved_commercial_decision on POST or PATCH /api/tickets
    decision_obj = {
        "decision": "Đổi mới cụm quạt làm mát theo bảo hành",
        "decision_date": "2026-12-28",
        "decision_source": "ERP-WR-147",
    }
    for low_role in ("staff", "engineer"):
        assert (
            client.post(
                "/api/tickets",
                headers=h[low_role],
                json={"title": "Yêu cầu bảo hành", "approved_commercial_decision": decision_obj},
            ).status_code
            == 403
        )
    plain_ticket = client.post("/api/tickets", headers=h["staff"], json={"title": "Ticket thường"}).json()["id"]
    for low_role in ("staff", "engineer"):
        assert (
            client.patch(
                f"/api/tickets/{plain_ticket}",
                headers=h[low_role],
                json={"approved_commercial_decision": decision_obj},
            ).status_code
            == 403
        )
    assert (
        client.patch(
            f"/api/tickets/{plain_ticket}",
            headers=h["manager"],
            json={"approved_commercial_decision": decision_obj},
        ).status_code
        == 200
    )

    # 4c) Generate package for plain_ticket, then revoke source & case -> reflected across analyze, approval, knowledge & dashboard
    assert (
        client.post(
            f"/api/tickets/{plain_ticket}/copilot/generate",
            headers=h["staff"],
            json={"ticket_description": "Biến tần SD700 báo lỗi OC E001"},
        ).status_code
        == 200
    )
    dash_before = client.get("/api/v1/dashboard/summary", headers=h["admin"]).json()
    assert dash_before["operations_health"]["active_approved_passages"] == 1
    assert dash_before["kpis"]["open_tickets"] == 1

    # Revoke source -> knowledge list hides it, GET /passages/{id} returns 403, POST /api/copilot/analyze returns 403, dashboard decrements active_approved_passages
    assert (
        client.post(
            "/api/auth/revocations",
            headers=h["manager"],
            json={"target_type": "source", "target_id": seeded["approved_doc_code"], "reason": "Errata"},
        ).status_code
        == 200
    )
    assert client.get("/api/knowledge/passages", headers=h["staff"]).json()["total"] == 0
    assert (
        client.get(f"/api/knowledge/passages/{seeded['approved_passage_id']}", headers=h["staff"]).status_code
        == 403
    )
    assert (
        client.post(
            "/api/copilot/analyze",
            headers=h["staff"],
            json={"ticket_description": "Biến tần SD700 báo lỗi OC E001"},
        ).status_code
        == 403
    )
    assert (
        client.get("/api/v1/dashboard/summary", headers=h["admin"]).json()["operations_health"]["active_approved_passages"]
        == 0
    )

    # Revoke case -> POST /api/copilot/analyze (with ticket_id), GET /api/v1/copilot/{id}/approval, and dashboard queue block/exclude it
    assert (
        client.post(
            "/api/auth/revocations",
            headers=h["admin"],
            json={"target_type": "case", "target_id": plain_ticket, "reason": "Case legal hold"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/copilot/analyze",
            headers=h["staff"],
            json={"ticket_id": plain_ticket, "ticket_description": "Biến tần SD700 báo lỗi OC E001"},
        ).status_code
        == 403
    )
    assert client.get(f"/api/v1/copilot/{plain_ticket}/approval", headers=h["staff"]).status_code == 403
    dash_after_case = client.get("/api/v1/dashboard/summary", headers=h["admin"]).json()
    assert dash_after_case["kpis"]["open_tickets"] == 0
    assert all(item["ticket_id"] != plain_ticket for item in dash_after_case["priority_queue"])

    # 4d) Fail-closed HTTP 503 when revocation store fails (even if get_current_user is overridden)
    app.dependency_overrides[app_main.get_current_user] = lambda: {
        "id": "u-admin",
        "email": "admin147@songnhat.vn",
        "role": "administrator",
    }
    app.dependency_overrides[app_main._copilot_role_guard] = lambda: {
        "id": "u-admin",
        "email": "admin147@songnhat.vn",
        "role": "administrator",
    }
    try:
        class _BrokenRevEngine:
            def connect(self):
                raise OperationalError("SELECT 1", {}, Exception("revocation store down"))

            def begin(self):
                raise OperationalError("BEGIN", {}, Exception("revocation store down"))

        with monkeypatch.context() as mp:
            mp.setattr(revocation_repository, "_build_engine", lambda _url: _BrokenRevEngine())
            revocation_repository._INITIALIZED_URLS.add(crm147_env["sync_url"])

            assert client.get(f"/api/v1/copilot/{plain_ticket}/approval").status_code == 503
            assert (
                client.post("/api/copilot/analyze", json={"ticket_description": "Biến tần SD700 lỗi E001"}).status_code
                == 503
            )
            assert client.get("/api/knowledge/passages").status_code == 503
            assert client.get(f"/api/knowledge/passages/{seeded['approved_passage_id']}").status_code == 503
            assert client.get("/api/v1/dashboard/summary").status_code == 503
    finally:
        app.dependency_overrides.pop(app_main.get_current_user, None)
        app.dependency_overrides.pop(app_main._copilot_role_guard, None)


# =============================================================================
# 5. REV 02 / REV 05 / Whitelist [snippet_id] PDF Sanitization / 800k Cap / Route Dedup
# =============================================================================
def test_5_rev02_rev05_snippet_id_pdf_strip_800k_cap_budget_kpi_rbac_and_no_duplicate_routes(crm147_env):
    client: TestClient = crm147_env["client"]
    h = crm147_env["headers"]
    session_factory = crm147_env["session_factory"]

    # 5a) Unified 800,000 VND monthly cost cap
    assert ticket_repository.DEFAULT_MONTHLY_COST_CAP_VND == 800_000.0 == copilot_engine.DEFAULT_MAX_MONTHLY_COST_VND

    # 5b) No duplicate POST /api/copilot/analyze in routers/copilot.py or duplicate GET /api/v1/copilot/budget on approval_router
    from app.api.v1 import camunda_workflow
    from routers import copilot as legacy_copilot_router

    legacy_paths = [(m, getattr(r, "path", "")) for r in legacy_copilot_router.router.routes for m in getattr(r, "methods", set())]
    assert ("POST", "/api/copilot/analyze") not in legacy_paths
    camunda_paths = [(m, getattr(r, "path", "")) for r in camunda_workflow.router.routes for m in getattr(r, "methods", set())]
    assert camunda_paths.count(("POST", "/api/copilot/analyze")) == 1
    approval_paths = [(m, getattr(r, "path", "")) for r in camunda_workflow.approval_router.routes for m in getattr(r, "methods", set())]
    assert approval_paths.count(("GET", "/api/v1/copilot/budget")) == 1
    assert "post" in app.openapi()["paths"].get("/api/copilot/analyze", {})

    # 5c) Governance RBAC on /budget and /kpi
    for gov_ep in (
        "/api/copilot/budget",
        "/api/v1/copilot/budget",
        "/api/copilot/kpi",
        "/api/copilot/stats",
        "/api/v1/copilot/kpi",
    ):
        assert client.get(gov_ep, headers=h["staff"]).status_code == 403
        assert client.get(gov_ep, headers=h["engineer"]).status_code == 403
        assert client.get(gov_ep, headers=h["manager"]).status_code == 200
        assert client.get(gov_ep, headers=h["admin"]).status_code == 200

    # 5d) Whitelist procedure: [snippet_id:...] stripped in _public_text() & PDF, MANAGER blocked 403 on approve,
    #     ENGINEER approves without setting ticket.status = "RESOLVED" (REV 02 + REV 05), and PDF exports 200 cleanly!
    entry = PROCEDURAL_WHITELIST["SN-PROC-INV-001"]
    verbatim_draft = render_whitelisted_procedure(entry)
    assert "[snippet_id:SN-PROC-INV-001]" in verbatim_draft
    assert "snippet_id" not in _public_text(verbatim_draft).lower()

    t_proc = client.post(
        "/api/tickets",
        headers=h["staff"],
        json={
            "title": "Reset biến tần SN-VFD-7500",
            "description": "Hướng dẫn reset lỗi phần mềm biến tần SN-VFD-7500 firmware v2.4.1 đã ngắt nguồn hoàn toàn",
            "product_code": "DRIVES",
            "intended_recipient": "customer-whitelist@factory.vn",
        },
    ).json()
    tid_proc = t_proc["id"]

    async def _seed_whitelist_pkg():
        async with session_factory() as session:
            session.add(
                CopilotPackage(
                    ticket_id=uuid.UUID(tid_proc),
                    intent="TECHNICAL_ESCALATION",
                    case_summary="Quy trình whitelist SN-PROC-INV-001",
                    citations=[],
                    draft=verbatim_draft,
                    draft_response=verbatim_draft,
                    approval_status="PENDING",
                    package_status="COMPLETED",
                    procedural_metadata=build_procedural_metadata(entry, signature_verified=True),
                    outcome_status="draft",
                )
            )
            await session.commit()

    asyncio.run(_seed_whitelist_pkg())

    # MANAGER cannot approve technical response (403 -> prevents export deadlock)
    assert (
        client.patch(f"/api/v1/copilot/{tid_proc}/approve", headers=h["manager"], json={"draft": verbatim_draft}).status_code
        == 403
    )
    assert (
        client.patch(f"/api/tickets/{tid_proc}/copilot/approve", headers=h["manager"], json={"draft": verbatim_draft}).status_code
        == 403
    )

    # ENGINEER approves -> succeeds 200, Ticket.status stays OPEN (REV 05), and PDF exports 200 without [snippet_id:...]
    ok_app = client.patch(
        f"/api/v1/copilot/{tid_proc}/approve",
        headers=h["engineer"],
        json={"draft": verbatim_draft},
    )
    assert ok_app.status_code == 200, ok_app.text
    assert client.get(f"/api/tickets/{tid_proc}", headers=h["staff"]).json()["status"] == "OPEN"

    pdf_res = client.get(f"/api/v1/copilot/{tid_proc}/export", headers=h["staff"])
    assert pdf_res.status_code == 200, pdf_res.text
    assert pdf_res.content.startswith(b"%PDF-")
    extracted_pdf = "\n".join(p.extract_text() or "" for p in PdfReader(BytesIO(pdf_res.content)).pages)
    assert "snippet_id" not in extracted_pdf.lower()
    assert "SN-PROC-INV-001" not in extracted_pdf
