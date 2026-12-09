"""CRM-92 (REV 02 / REV 03 / REV 04 / REV 05 / REV 07 / OPS 07):
1-Business-Day Approval Expiry, Binding Verification, Auto-Invalidation & 9-State Outcome Lifecycle Tests.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.main as app_main
from app.api.v1.camunda_workflow import reset_approval_cache
from app.camunda.worker import reset_process_store
from app.main import Base, app, get_db
from app.repositories import revocation_repository, ticket_repository, user_repository
from app.schemas.copilot import VALID_OUTCOME_STATUSES
from models import Category, CopilotPackage, KnowledgePassage, Product, Ticket

REPO_ROOT = Path(__file__).resolve().parents[2]
MIGRATION_007 = REPO_ROOT / "backend" / "migrations" / "007_add_approval_lifecycle_outcomes.sql"
SCHEMA_SQL = REPO_ROOT / "docs" / "database" / "schema.sql"


def test_migration_007_and_copilot_package_columns_match_spec():
    assert MIGRATION_007.exists(), "007_add_approval_lifecycle_outcomes.sql must exist"
    sql = MIGRATION_007.read_text(encoding="utf-8")
    required_cols = (
        "intended_recipient",
        "approved_text_hash",
        "source_versions",
        "policy_version",
        "approval_expires_at",
        "invalidation_reason",
        "outcome_status",
        "outcome_evidence",
    )
    for col in required_cols:
        assert col in sql, f"Missing column '{col}' in 007_add_approval_lifecycle_outcomes.sql"
        assert col in SCHEMA_SQL.read_text(encoding="utf-8"), f"Missing '{col}' in schema.sql"

    orm_cols = set(CopilotPackage.__table__.columns.keys())
    assert set(required_cols) <= orm_cols

    assert len(VALID_OUTCOME_STATUSES) == 9
    for st in VALID_OUTCOME_STATUSES:
        assert st in sql


def test_add_business_days_skips_weekends():
    # Thursday 2026-12-10 14:30 UTC -> Friday 2026-12-11 14:30 UTC
    thu = datetime(2026, 12, 10, 14, 30, tzinfo=timezone.utc)
    assert ticket_repository.add_business_days(thu, 1) == datetime(2026, 12, 11, 14, 30, tzinfo=timezone.utc)

    # Friday 2026-12-11 15:00 UTC -> Monday 2026-12-14 15:00 UTC (skips Sat & Sun)
    fri = datetime(2026, 12, 11, 15, 0, tzinfo=timezone.utc)
    assert ticket_repository.add_business_days(fri, 1) == datetime(2026, 12, 14, 15, 0, tzinfo=timezone.utc)

    # Saturday 2026-12-12 09:00 UTC -> Monday 2026-12-14 09:00 UTC
    sat = datetime(2026, 12, 12, 9, 0, tzinfo=timezone.utc)
    assert ticket_repository.add_business_days(sat, 1) == datetime(2026, 12, 14, 9, 0, tzinfo=timezone.utc)


@pytest.fixture
def crm92_env(monkeypatch: pytest.MonkeyPatch):
    revocation_repository.reset_all()
    reset_process_store()
    reset_approval_cache()

    test_engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    TestSessionLocal = sessionmaker(
        bind=test_engine, class_=AsyncSession, expire_on_commit=False
    )
    monkeypatch.setattr(app_main, "AsyncSessionLocal", TestSessionLocal)

    created_emails: list[str] = []

    def register_user(email: str, password: str, role: str, full_name: str) -> dict:
        created_emails.append(email.lower())
        return user_repository.add_user(email, password, full_name=full_name, role=role)

    async def _seed() -> dict[str, str]:
        async with test_engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        async with TestSessionLocal() as session:
            prod = Product(code="DRIVES", name="Biến tần (Drives)")
            cat = Category(code="TECHNICAL_ESCALATION", name="Chuyển cấp kỹ thuật")
            session.add_all([prod, cat])
            await session.flush()

            passage = KnowledgePassage(
                product_id=prod.id,
                document_name="Hướng dẫn cài đặt biến tần SD700",
                document_code="SD700-UM-CRM92",
                section_number="5.1",
                section_name="Bảo vệ quá dòng E001",
                page_number=62,
                passage_content="Lỗi OC E001 trên biến tần SD700: kiểm tra tải cơ khí và P3.05.",
                is_approved=True,
                approved_at=datetime.now(timezone.utc),
                approved_by="mgr92@songnhat.vn",
                passage_metadata={"version": "v3.0", "status": "current"},
            )
            session.add(passage)
            await session.flush()

            ticket = Ticket(
                ticket_number="CASE-CRM92-01",
                product_id=prod.id,
                category_id=cat.id,
                subject="Biến tần SD700 báo lỗi E001",
                description="Biến tần SD700 báo lỗi E001 quá dòng khi tăng tốc",
                serial_number="SN-SD700-100",
                firmware_version="v3.0",
                status="OPEN",
                priority="HIGH",
                created_by="staff92@songnhat.vn",
                intended_recipient="khachhang-a@nhamay.vn",
            )
            session.add(ticket)
            await session.flush()

            pkg = CopilotPackage(
                ticket_id=ticket.id,
                intent="TECHNICAL_ESCALATION",
                case_summary="Triệu chứng: SD700 lỗi E001",
                missing_facts=["Dòng r0027"],
                citations=[
                    {
                        "passage_id": str(passage.id),
                        "document_title": "Hướng dẫn cài đặt biến tần SD700",
                        "document_code": "SD700-UM-CRM92",
                        "page_number": 62,
                        "content_snippet": "Kiểm tra tải cơ khí và P3.05.",
                        "section": "5.1 - Bảo vệ quá dòng E001",
                        "version": "v3.0",
                        "status": "current",
                    }
                ],
                next_step="Kiểm tra tải cơ khí.",
                draft="Chào quý khách, vui lòng kiểm tra tải cơ khí và giới hạn dòng P3.05 theo tài liệu SD700 trang 62.",
                draft_response="Chào quý khách, vui lòng kiểm tra tải cơ khí và giới hạn dòng P3.05 theo tài liệu SD700 trang 62.",
                approval_status="PENDING",
                outcome_status="draft",
            )
            session.add(pkg)
            await session.commit()
            return {
                "ticket_id": str(ticket.id),
                "ticket_number": ticket.ticket_number,
                "passage_id": str(passage.id),
                "document_code": "SD700-UM-CRM92",
            }

    seeded = asyncio.run(_seed())
    register_user("staff92@songnhat.vn", "Staff92@123", "support_agent", "Staff 92")
    register_user("eng92@songnhat.vn", "Eng92@123", "technical_approver", "Engineer 92")
    register_user("mgr92@songnhat.vn", "Mgr92@123", "knowledge_steward", "Manager 92")

    async def _override_get_db():
        async with TestSessionLocal() as session:
            yield session

    app.dependency_overrides[get_db] = _override_get_db
    client = TestClient(app)

    def login_headers(email: str, password: str) -> dict[str, str]:
        res = client.post("/api/auth/login", json={"email": email, "password": password})
        assert res.status_code == 200, res.text
        return {"Authorization": f"Bearer {res.json()['access_token']}"}

    try:
        yield {
            "client": client,
            "seeded": seeded,
            "session_factory": TestSessionLocal,
            "login_headers": login_headers,
        }
    finally:
        app.dependency_overrides.pop(get_db, None)
        for em in created_emails:
            user_repository._USERS.pop(em, None)
        revocation_repository.reset_all()
        reset_process_store()
        reset_approval_cache()
        asyncio.run(test_engine.dispose())


def test_approve_locks_bindings_and_blocks_export_after_1_business_day_or_tampering(
    crm92_env,
    monkeypatch: pytest.MonkeyPatch,
):
    """CRM-92 Step 1 & 2 (REV 02/03/OPS 07): Locks recipient, SHA-256 hash, source/policy versions, and 1-business-day expiry."""
    client: TestClient = crm92_env["client"]
    ticket_id = crm92_env["seeded"]["ticket_id"]
    passage_id = crm92_env["seeded"]["passage_id"]
    staff_headers = crm92_env["login_headers"]("staff92@songnhat.vn", "Staff92@123")
    eng_headers = crm92_env["login_headers"]("eng92@songnhat.vn", "Eng92@123")

    # 1) Approve response -> locks all 5 bindings + sets outcome_status = 'approved'
    app_res = client.patch(
        f"/api/v1/copilot/{ticket_id}/approve",
        headers=eng_headers,
        json={"approved_by": "eng92@songnhat.vn"},
    )
    assert app_res.status_code == 200, app_res.text
    body = app_res.json()
    assert body["intended_recipient"] == "khachhang-a@nhamay.vn"
    assert body["approved_text_hash"] and len(body["approved_text_hash"]) == 64
    assert body["source_versions"]["SD700-UM-CRM92"] == "v3.0"
    assert body["policy_version"] == "songnhat-rfp-policy-v1.0"
    assert body["approval_expires_at"] is not None
    assert body["outcome_status"] == "approved"

    state_res = client.get(f"/api/v1/copilot/{ticket_id}/approval", headers=staff_headers)
    assert state_res.status_code == 200
    assert state_res.json()["can_export"] is True
    assert state_res.json()["is_approval_expired"] is False

    # 2) Export with mismatched query intended_recipient -> blocked 409
    bad_recip = client.get(
        f"/api/v1/copilot/{ticket_id}/export",
        params={"intended_recipient": "wrong@competitor.vn"},
        headers=staff_headers,
    )
    assert bad_recip.status_code == 409
    assert "khachhang-a@nhamay.vn" in bad_recip.json()["detail"]

    # 3) Valid export succeeds -> advances outcome_status to 'exported'
    ok_exp = client.get(f"/api/v1/copilot/{ticket_id}/export", headers=staff_headers)
    assert ok_exp.status_code == 200
    assert client.get(f"/api/v1/copilot/{ticket_id}/approval", headers=staff_headers).json()["outcome_status"] == "exported"

    # 4) Policy version drift -> blocked 409
    monkeypatch.setenv("COPILOT_POLICY_VERSION", "songnhat-rfp-policy-v2.0")
    pol_block = client.get(f"/api/v1/copilot/{ticket_id}/export", headers=staff_headers)
    assert pol_block.status_code == 409
    assert "chính sách" in pol_block.json()["detail"].lower()
    monkeypatch.delenv("COPILOT_POLICY_VERSION", raising=False)

    # 5) Direct DB tampering of draft text (approved_text_hash mismatch) -> blocked 409
    async def _tamper_text(new_text: str):
        async with crm92_env["session_factory"]() as session:
            pkg = await ticket_repository.get_latest_package_for_ticket(session, ticket_repository._uuid(ticket_id) if hasattr(ticket_repository, "_uuid") else __import__("uuid").UUID(ticket_id))
            pkg.draft_response = new_text
            await session.commit()

    asyncio.run(_tamper_text("Văn bản đã bị sửa lén sau khi kỹ sư duyệt!"))
    hash_block = client.get(f"/api/v1/copilot/{ticket_id}/export", headers=staff_headers)
    assert hash_block.status_code == 409
    assert "approved_text_hash" in hash_block.json()["detail"]

    # Restore exact approved text, then bump source version in DB -> blocked 409
    asyncio.run(_tamper_text("Chào quý khách, vui lòng kiểm tra tải cơ khí và giới hạn dòng P3.05 theo tài liệu SD700 trang 62."))
    async def _bump_source_version():
        async with crm92_env["session_factory"]() as session:
            kp = await session.get(KnowledgePassage, __import__("uuid").UUID(passage_id))
            kp.passage_metadata = {"version": "v4.0", "status": "current"}
            await session.commit()

    asyncio.run(_bump_source_version())
    ver_block = client.get(f"/api/v1/copilot/{ticket_id}/export", headers=staff_headers)
    assert ver_block.status_code == 409
    assert "v4.0" in ver_block.json()["detail"]

    # Re-approve against v4.0 -> export works again, then expire past 1 business day -> blocked 409
    reapp = client.patch(
        f"/api/v1/copilot/{ticket_id}/approve",
        headers=eng_headers,
        json={"approved_by": "eng92@songnhat.vn"},
    )
    assert reapp.status_code == 200
    assert client.get(f"/api/v1/copilot/{ticket_id}/export", headers=staff_headers).status_code == 200

    async def _expire_approval():
        async with crm92_env["session_factory"]() as session:
            pkg = await ticket_repository.get_latest_package_for_ticket(session, __import__("uuid").UUID(ticket_id))
            past = datetime.now(timezone.utc) - timedelta(days=4)
            pkg.reviewed_at = past
            pkg.approval_expires_at = ticket_repository.compute_approval_expiry(past)
            await session.commit()

    asyncio.run(_expire_approval())
    expired_state = client.get(f"/api/v1/copilot/{ticket_id}/approval", headers=staff_headers).json()
    assert expired_state["is_approval_expired"] is True
    assert expired_state["can_export"] is False

    exp_block = client.get(f"/api/v1/copilot/{ticket_id}/export", headers=staff_headers)
    assert exp_block.status_code == 409
    assert "1 ngày làm việc" in exp_block.json()["detail"]


def test_auto_invalidation_on_new_reply_recipient_change_device_change_and_source_revocation(crm92_env):
    """CRM-92 Step 3 & DoD 1 (REV 07): New note, recipient change, device change, or source withdrawal invalidates approval."""
    client: TestClient = crm92_env["client"]
    ticket_id = crm92_env["seeded"]["ticket_id"]
    doc_code = crm92_env["seeded"]["document_code"]
    staff_headers = crm92_env["login_headers"]("staff92@songnhat.vn", "Staff92@123")
    eng_headers = crm92_env["login_headers"]("eng92@songnhat.vn", "Eng92@123")
    mgr_headers = crm92_env["login_headers"]("mgr92@songnhat.vn", "Mgr92@123")

    # Approve via /api/tickets/{id}/copilot/approve alias
    assert client.patch(f"/api/tickets/{ticket_id}/copilot/approve", headers=eng_headers).status_code == 200

    # A) Add new ticket note/reply -> auto-invalidated
    note_res = client.post(
        f"/api/tickets/{ticket_id}/notes",
        headers=staff_headers,
        json={"content": "Khách hàng vừa gửi thêm thông số dòng ngắt 85A và báo có mùi khét nhẹ."},
    )
    assert note_res.status_code == 201

    st_after_note = client.get(f"/api/v1/copilot/{ticket_id}/approval", headers=staff_headers).json()
    assert st_after_note["invalidation_reason"] is not None
    assert "REV 07" in st_after_note["invalidation_reason"]
    assert st_after_note["can_export"] is False

    exp_after_note = client.get(f"/api/v1/copilot/{ticket_id}/export", headers=staff_headers)
    assert exp_after_note.status_code == 409
    assert "bình luận/phản hồi mới" in exp_after_note.json()["detail"]

    # Re-approve -> valid again
    assert client.patch(f"/api/tickets/{ticket_id}/copilot/approve", headers=eng_headers).status_code == 200
    assert client.get(f"/api/v1/copilot/{ticket_id}/export", headers=staff_headers).status_code == 200

    # B) Change recipient on ticket -> auto-invalidated
    upd_recip = client.patch(
        f"/api/tickets/{ticket_id}",
        headers=staff_headers,
        json={"intended_recipient": "khachhang-moi@xuong2.vn"},
    )
    assert upd_recip.status_code == 200

    exp_after_recip = client.get(f"/api/v1/copilot/{ticket_id}/export", headers=staff_headers)
    assert exp_after_recip.status_code == 409
    assert "người nhận" in exp_after_recip.json()["detail"].lower()

    # Re-approve for new recipient -> valid again
    assert client.patch(f"/api/tickets/{ticket_id}/copilot/approve", headers=eng_headers).status_code == 200

    # C) Change device serial_number -> auto-invalidated
    upd_dev = client.patch(
        f"/api/tickets/{ticket_id}",
        headers=staff_headers,
        json={"serial_number": "SN-SD700-CHANGED-999"},
    )
    assert upd_dev.status_code == 200
    exp_after_dev = client.get(f"/api/v1/copilot/{ticket_id}/export", headers=staff_headers)
    assert exp_after_dev.status_code == 409
    assert "thiết bị" in exp_after_dev.json()["detail"].lower()

    # Re-approve -> then D) Revoke cited source -> auto-invalidated in DB
    assert client.patch(f"/api/tickets/{ticket_id}/copilot/approve", headers=eng_headers).status_code == 200
    rev_res = client.post(
        "/api/auth/revocations",
        headers=mgr_headers,
        json={"target_type": "source", "target_id": doc_code, "reason": "Errata withdrawal"},
    )
    assert rev_res.status_code == 200
    st_after_rev = client.get(f"/api/v1/copilot/{ticket_id}/approval", headers=staff_headers).json()
    assert st_after_rev["invalidation_reason"] is not None
    assert doc_code in st_after_rev["invalidation_reason"]


def test_9_outcome_lifecycle_statuses_separated_from_ticket_and_mandatory_evidence(crm92_env):
    """CRM-92 Step 4 & DoD 2 (REV 04/REV 05): 9 outcome states separated from Ticket.status + mandatory evidence."""
    client: TestClient = crm92_env["client"]
    ticket_id = crm92_env["seeded"]["ticket_id"]
    staff_headers = crm92_env["login_headers"]("staff92@songnhat.vn", "Staff92@123")

    # 1) Missing mandatory actor/timestamp/evidence_source on action_reported & customer_confirmed_resolved -> 422
    for strict_state in ("action_reported", "customer_confirmed_resolved"):
        bad = client.patch(
            f"/api/v1/copilot/{ticket_id}/outcome",
            headers=staff_headers,
            json={"outcome_status": strict_state},
        )
        assert bad.status_code == 422, f"Expected 422 when evidence missing for {strict_state}: {bad.text}"

    # 2) Step through all 9 separated outcome statuses while Ticket.status stays 'OPEN'
    ordered_walk = [
        ("draft", {}),
        ("approved", {}),
        ("exported", {}),
        (
            "action_reported",
            {
                "actor": "staff92@songnhat.vn",
                "timestamp": "2026-12-07T09:00:00Z",
                "evidence_source": "Biên bản gửi email hướng dẫn #EM-2026-92",
            },
        ),
        ("action_verified", {"note": "Kỹ sư xác nhận khách đã chỉnh P3.05"}),
        ("awaiting_customer", {}),
        (
            "customer_confirmed_resolved",
            {
                "actor": "staff92@songnhat.vn",
                "timestamp": "2026-12-07T11:30:00Z",
                "evidence_source": "Email phản hồi xác nhận máy chạy ổn định từ khách hàng",
            },
        ),
        ("reopened", {"note": "Khách báo tải nặng ca chiều cần theo dõi thêm"}),
        ("administratively_closed", {"note": "Đóng hành chính do hết SLA chờ phản hồi"}),
    ]

    for state_name, extra in ordered_walk:
        res = client.patch(
            f"/api/v1/copilot/{ticket_id}/outcome",
            headers=staff_headers,
            json={"outcome_status": state_name, **extra},
        )
        assert res.status_code == 200, res.text
        data = res.json()
        assert data["outcome_status"] == state_name
        # Ticket status MUST remain OPEN (never conflated with outcome_status)
        assert data["ticket_status"] == "OPEN"

    # 3) Closing Ticket administratively (Ticket.status = 'CLOSED') does NOT turn outcome_status into customer_confirmed_resolved
    close_ticket = client.patch(
        f"/api/tickets/{ticket_id}",
        headers=staff_headers,
        json={"status": "CLOSED"},
    )
    assert close_ticket.status_code == 200
    outcome_check = client.get(f"/api/tickets/{ticket_id}/copilot/outcome", headers=staff_headers).json()
    assert outcome_check["ticket_status"] == "CLOSED"
    assert outcome_check["outcome_status"] == "administratively_closed"

    # 4) Direct transition administratively_closed -> customer_confirmed_resolved is blocked (409 Conflict)
    illegal = client.patch(
        f"/api/v1/copilot/{ticket_id}/outcome",
        headers=staff_headers,
        json={
            "outcome_status": "customer_confirmed_resolved",
            "actor": "staff92@songnhat.vn",
            "timestamp": "2026-12-07T14:00:00Z",
            "evidence_source": "Thử chuyển thẳng từ đóng hành chính",
        },
    )
    assert illegal.status_code == 409

    # Must reopen first, then customer_confirmed_resolved succeeds
    assert (
        client.patch(
            f"/api/v1/copilot/{ticket_id}/outcome",
            headers=staff_headers,
            json={"outcome_status": "reopened"},
        ).status_code
        == 200
    )
    legal = client.patch(
        f"/api/tickets/{ticket_id}/copilot/outcome",
        headers=staff_headers,
        json={
            "outcome_status": "customer_confirmed_resolved",
            "actor": "staff92@songnhat.vn",
            "timestamp": "2026-12-07T15:00:00Z",
            "evidence_source": "Khách hàng gửi biên bản nghiệm thu chạy tải ổn định",
        },
    )
    assert legal.status_code == 200
    assert legal.json()["outcome_status"] == "customer_confirmed_resolved"
    assert len(legal.json()["outcome_evidence"]["history"]) >= 10
