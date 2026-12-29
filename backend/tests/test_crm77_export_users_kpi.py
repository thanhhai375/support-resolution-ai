"""Automated unit & integration tests for CRM-77:
1. Live export access & revocation verification on GET /api/v1/copilot/{ticket_id}/export (REV 03, SEC 04).
2. Admin user management APIs GET/PATCH /api/auth/users (4 roles + lock/unlock via revocation_repository).
3. Copilot KPI statistics API GET /api/copilot/kpi from DB (Useful Assistance Rate & Engineer Escalation Rate).
"""
from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.main as app_main
from app.api.v1.camunda_workflow import reset_approval_cache
from app.camunda.worker import reset_process_store
from app.core.config import settings
from app.main import Base, app, get_db
from app.repositories import revocation_repository, user_repository
from models import Category, CopilotPackage, KnowledgePassage, Product, Ticket


@pytest.fixture
def crm77_env(monkeypatch: pytest.MonkeyPatch):
    """Isolated SQLite in-memory DB + clean auth/revocation state for CRM-77 tests."""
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

    users_created: list[str] = []

    def register_user(
        email: str,
        password: str,
        role: str,
        full_name: str = "Test User",
        allowed_accounts: list[str] | None = None,
        allowed_cases: list[str] | None = None,
    ) -> dict:
        users_created.append(email.lower())
        return user_repository.add_user(
            email,
            password,
            full_name=full_name,
            role=role,
            allowed_accounts=allowed_accounts,
            allowed_cases=allowed_cases,
        )

    async def _init_schema() -> dict[str, uuid.UUID | str]:
        async with test_engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        async with TestSessionLocal() as session:
            prod = Product(code="DRIVES", name="Biến tần (Drives)")
            cat_doc = Category(code="DOCUMENT_REQUEST", name="Yêu cầu tài liệu")
            cat_prog = Category(code="SERVICE_PROGRESS", name="Tiến độ dịch vụ")
            cat_tech = Category(code="TECHNICAL_ESCALATION", name="Chuyển cấp kỹ thuật")
            session.add_all([prod, cat_doc, cat_prog, cat_tech])
            await session.flush()

            passage = KnowledgePassage(
                product_id=prod.id,
                document_name="ABB ACS580 Firmware Manual",
                document_code="DOC-ACS580-77",
                section_number="7.3",
                section_name="Fault Tracing",
                page_number=312,
                passage_content="Kiểm tra thông số thời gian tăng tốc 23.12 và cách điện cáp động cơ.",
                is_approved=True,
                approved_at=datetime.now(timezone.utc),
                approved_by="steward@songnhat.vn",
                passage_metadata={"version": "v2.14", "status": "current"},
            )
            session.add(passage)
            await session.flush()

            ticket = Ticket(
                ticket_number="CASE-CRM77-01",
                product_id=prod.id,
                category_id=cat_tech.id,
                subject="Biến tần ACS580 báo lỗi quá dòng 2310",
                description="Báo lỗi 2310 khi khởi động tải nặng",
                status="RESOLVED",
                priority="HIGH",
                created_by="staff77@songnhat.vn",
                assigned_to="eng77@songnhat.vn",
            )
            session.add(ticket)
            await session.flush()

            pkg = CopilotPackage(
                ticket_id=ticket.id,
                intent="TECHNICAL_ESCALATION",
                case_summary="Triệu chứng: Lỗi 2310 quá dòng",
                missing_facts=["Mã Serial"],
                citations=[
                    {
                        "passage_id": str(passage.id),
                        "document_title": "ABB ACS580 Firmware Manual",
                        "document_code": "DOC-ACS580-77",
                        "page_number": 312,
                        "content_snippet": "Kiểm tra thông số thời gian tăng tốc 23.12.",
                        "section": "7.3 - Fault Tracing",
                        "version": "v2.14",
                        "status": "current",
                    }
                ],
                next_step="Kiểm tra cáp động cơ.",
                draft="Chào quý khách, vui lòng kiểm tra thời gian tăng tốc 23.12 theo tài liệu ACS580 trang 312.",
                draft_response="Chào quý khách, vui lòng kiểm tra thời gian tăng tốc 23.12 theo tài liệu ACS580 trang 312.",
                approval_status="APPROVED",
                reviewed_by="eng77@songnhat.vn",
                reviewed_at=datetime.now(timezone.utc),
                grounding_score=1.0,
                latency_ms=42.5,
            )
            session.add(pkg)
            await session.commit()
            return {
                "prod_id": prod.id,
                "cat_doc_id": cat_doc.id,
                "cat_prog_id": cat_prog.id,
                "cat_tech_id": cat_tech.id,
                "passage_id": passage.id,
                "ticket_id": ticket.id,
                "ticket_number": ticket.ticket_number,
            }

    seeded = asyncio.run(_init_schema())

    register_user("staff77@songnhat.vn", "Staff77@123", "support_agent", "Staff 77")
    register_user("eng77@songnhat.vn", "Eng77@123", "technical_approver", "Engineer 77")
    register_user("mgr77@songnhat.vn", "Mgr77@123", "knowledge_steward", "Manager 77")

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
            "register_user": register_user,
            "login_headers": login_headers,
        }
    finally:
        app.dependency_overrides.pop(get_db, None)
        for email in users_created:
            user_repository._USERS.pop(email, None)
        revocation_repository.reset_all()
        reset_process_store()
        reset_approval_cache()
        asyncio.run(test_engine.dispose())


# =============================================================================
# 1. LIVE EXPORT ACCESS & REVOCATION VERIFICATION (REV 03, SEC 04)
# =============================================================================
def test_export_pdf_succeeds_for_authorized_staff_and_alias_route(crm77_env):
    client = crm77_env["client"]
    ticket_id = str(crm77_env["seeded"]["ticket_id"])
    staff_headers = crm77_env["login_headers"]("staff77@songnhat.vn", "Staff77@123")

    for url in (
        f"/api/v1/copilot/{ticket_id}/export",
        f"/api/tickets/{ticket_id}/copilot/export",
    ):
        res = client.get(url, headers=staff_headers)
        assert res.status_code == 200, res.text
        assert res.headers["content-type"].startswith("application/pdf")
        assert res.content.startswith(b"%PDF-")


def test_export_pdf_blocks_403_when_cited_source_is_revoked(crm77_env):
    client = crm77_env["client"]
    ticket_id = str(crm77_env["seeded"]["ticket_id"])
    staff_headers = crm77_env["login_headers"]("staff77@songnhat.vn", "Staff77@123")
    mgr_headers = crm77_env["login_headers"]("mgr77@songnhat.vn", "Mgr77@123")

    # Knowledge steward withdraws DOC-ACS580-77 after draft was already approved
    rev = client.post(
        "/api/auth/revocations",
        headers=mgr_headers,
        json={
            "target_type": "source",
            "target_id": "DOC-ACS580-77",
            "reason": "Safety errata issued",
        },
    )
    assert rev.status_code == 200

    # Live export check immediately blocks with 403
    blocked = client.get(f"/api/v1/copilot/{ticket_id}/export", headers=staff_headers)
    assert blocked.status_code == 403
    assert "DOC-ACS580-77" in blocked.json()["detail"]

    alias_blocked = client.get(f"/api/tickets/{ticket_id}/copilot/export", headers=staff_headers)
    assert alias_blocked.status_code == 403


def test_export_pdf_blocks_403_when_db_passage_unapproved_or_case_revoked(crm77_env):
    client = crm77_env["client"]
    ticket_id = str(crm77_env["seeded"]["ticket_id"])
    ticket_number = str(crm77_env["seeded"]["ticket_number"])
    passage_id = crm77_env["seeded"]["passage_id"]
    staff_headers = crm77_env["login_headers"]("staff77@songnhat.vn", "Staff77@123")
    admin_headers = crm77_env["login_headers"](settings.seed_admin_email, settings.seed_admin_password)

    # 1) Revoke case by business ticket_number -> 403
    client.post(
        "/api/auth/revocations",
        headers=admin_headers,
        json={"target_type": "case", "target_id": ticket_number, "reason": "Customer hold"},
    )
    assert client.get(f"/api/v1/copilot/{ticket_id}/export", headers=staff_headers).status_code == 403

    # Restore case -> 200 again
    client.post(
        "/api/auth/revocations/restore",
        headers=admin_headers,
        json={"target_type": "case", "target_id": ticket_number},
    )
    assert client.get(f"/api/v1/copilot/{ticket_id}/export", headers=staff_headers).status_code == 200

    # 2) Unapprove passage directly in PostgreSQL/SQLite knowledge_passages -> 403
    async def _unapprove():
        async with crm77_env["session_factory"]() as session:
            kp = await session.get(KnowledgePassage, passage_id)
            kp.is_approved = False
            await session.commit()

    asyncio.run(_unapprove())
    res = client.get(f"/api/v1/copilot/{ticket_id}/export", headers=staff_headers)
    assert res.status_code == 403


def test_export_pdf_enforces_case_scope_and_fails_closed_503(crm77_env):
    client = crm77_env["client"]
    ticket_id = str(crm77_env["seeded"]["ticket_id"])

    crm77_env["register_user"](
        "scoped-staff@songnhat.vn",
        "Scoped@123",
        "support_agent",
        "Scoped Staff",
        allowed_cases=["OTHER-CASE-999"],
    )
    scoped_headers = crm77_env["login_headers"]("scoped-staff@songnhat.vn", "Scoped@123")

    # Out-of-scope case -> 403
    denied = client.get(f"/api/v1/copilot/{ticket_id}/export", headers=scoped_headers)
    assert denied.status_code == 403

    # Manager (knowledge_steward) is not in EXPORT_ALLOWED_ROLES -> 403
    mgr_headers = crm77_env["login_headers"]("mgr77@songnhat.vn", "Mgr77@123")
    assert client.get(f"/api/v1/copilot/{ticket_id}/export", headers=mgr_headers).status_code == 403

    # Policy service unavailable -> 503 fail closed
    staff_headers = crm77_env["login_headers"]("staff77@songnhat.vn", "Staff77@123")
    revocation_repository.set_authoritative_check_available(False)
    unavailable = client.get(f"/api/v1/copilot/{ticket_id}/export", headers=staff_headers)
    assert unavailable.status_code == 503


# =============================================================================
# 2. ADMIN USER MANAGEMENT API (GET & PATCH /api/auth/users)
# =============================================================================
def test_admin_users_rbac_enforced(crm77_env):
    client = crm77_env["client"]

    # Unauthenticated -> 401
    assert client.get("/api/auth/users").status_code == 401
    assert client.patch("/api/auth/users", json={"email": "staff77@songnhat.vn", "role": "ENGINEER"}).status_code == 401

    # STAFF, ENGINEER, MANAGER -> 403
    for email, pw in [
        ("staff77@songnhat.vn", "Staff77@123"),
        ("eng77@songnhat.vn", "Eng77@123"),
        ("mgr77@songnhat.vn", "Mgr77@123"),
    ]:
        headers = crm77_env["login_headers"](email, pw)
        assert client.get("/api/auth/users", headers=headers).status_code == 403
        assert (
            client.patch(
                "/api/auth/users/staff77@songnhat.vn",
                headers=headers,
                json={"role": "ENGINEER"},
            ).status_code
            == 403
        )


def test_admin_users_list_role_update_and_lock_unlock_via_revocation(crm77_env):
    client = crm77_env["client"]
    admin_headers = crm77_env["login_headers"](settings.seed_admin_email, settings.seed_admin_password)
    staff_headers = crm77_env["login_headers"]("staff77@songnhat.vn", "Staff77@123")

    # 1) GET /api/auth/users returns JSON array compatible with frontend userManagementService.ts
    list_res = client.get("/api/auth/users", headers=admin_headers)
    assert list_res.status_code == 200
    data = list_res.json()
    assert isinstance(data, list)
    assert len(data) >= 4
    emails = {item["email"]: item for item in data}
    assert emails[settings.seed_admin_email]["role"] == "ADMIN"
    assert emails[settings.seed_admin_email]["is_protected"] is True
    assert emails["staff77@songnhat.vn"]["role"] == "STAFF"
    assert emails["staff77@songnhat.vn"]["is_active"] is True
    assert emails["staff77@songnhat.vn"]["isActive"] is True

    # 2) PATCH /api/auth/users/{email} -> promote STAFF to ENGINEER (4-role assignment)
    role_res = client.patch(
        "/api/auth/users/staff77@songnhat.vn",
        headers=admin_headers,
        json={"role": "ENGINEER"},
    )
    assert role_res.status_code == 200
    assert role_res.json()["role"] == "ENGINEER"
    assert role_res.json()["legacy_role"] == "technical_approver"

    # Invalid role -> 422
    bad_role = client.patch(
        "/api/auth/users/staff77@songnhat.vn",
        headers=admin_headers,
        json={"role": "SUPERUSER"},
    )
    assert bad_role.status_code == 422

    # 3) PATCH /api/auth/users -> lock account via revocation_repository
    lock_res = client.patch(
        "/api/auth/users",
        headers=admin_headers,
        json={"email": "staff77@songnhat.vn", "isActive": False, "reason": "Security audit"},
    )
    assert lock_res.status_code == 200
    assert lock_res.json()["is_active"] is False
    assert lock_res.json()["isActive"] is False
    assert revocation_repository.is_user_revoked("staff77@songnhat.vn") is True

    # Active JWT immediately rejected (401) and login blocked (403)
    assert client.get("/api/auth/me", headers=staff_headers).status_code == 401
    assert (
        client.post(
            "/api/auth/login",
            json={"email": "staff77@songnhat.vn", "password": "Staff77@123"},
        ).status_code
        == 403
    )

    # 4) Unlock account by user ID -> restores access immediately
    staff_id = lock_res.json()["id"]
    unlock_res = client.patch(
        f"/api/auth/users/{staff_id}",
        headers=admin_headers,
        json={"is_active": True},
    )
    assert unlock_res.status_code == 200
    assert unlock_res.json()["is_active"] is True
    assert revocation_repository.is_user_revoked("staff77@songnhat.vn") is False
    assert client.get("/api/auth/me", headers=staff_headers).status_code == 200

    # 5) Protected root admin cannot be locked or demoted -> 400
    protect_res = client.patch(
        f"/api/auth/users/{settings.seed_admin_email}",
        headers=admin_headers,
        json={"is_active": False},
    )
    assert protect_res.status_code == 400


# =============================================================================
# 3. COPILOT KPI STATISTICS API FROM DB (GET /api/copilot/kpi)
# =============================================================================
def test_copilot_kpi_statistics_calculates_rates_from_db(crm77_env):
    client = crm77_env["client"]
    seeded = crm77_env["seeded"]
    staff_headers = crm77_env["login_headers"]("staff77@songnhat.vn", "Staff77@123")

    # Unauthenticated -> 401
    assert client.get("/api/copilot/kpi").status_code == 401

    # Add 4 more tickets (total = 5 tickets):
    # - Ticket 1 (already seeded): TECHNICAL_ESCALATION, APPROVED -> escalated (1), approved (1)
    # - Ticket 2: DOCUMENT_REQUEST, APPROVED -> not escalated, approved (2)
    # - Ticket 3: SERVICE_PROGRESS, APPROVED -> not escalated, approved (3)
    # - Ticket 4: DOCUMENT_REQUEST, REJECTED -> escalated (2, rejected requires engineer), rejected (1)
    # - Ticket 5: DOCUMENT_REQUEST + is_hazard_escalated=True, PENDING -> escalated (3, hazard), pending (1)
    # Expected:
    #   reviewed_packages = 4 (3 APPROVED + 1 REJECTED) -> useful_assistance_rate = 75.0%
    #   escalated_tickets = 3 / 5 -> engineer_escalation_rate = 60.0%
    #   hazard_escalated_tickets = 1 / 5 -> safety_alert_rate = 20.0%
    async def _seed_more_kpi_rows():
        async with crm77_env["session_factory"]() as session:
            t2 = Ticket(
                ticket_number="CASE-CRM77-02",
                product_id=seeded["prod_id"],
                category_id=seeded["cat_doc_id"],
                subject="Xin manual M2BAX",
                status="RESOLVED",
                priority="LOW",
            )
            t3 = Ticket(
                ticket_number="CASE-CRM77-03",
                product_id=seeded["prod_id"],
                category_id=seeded["cat_prog_id"],
                subject="Tra cứu tiến độ bảo hành",
                status="RESOLVED",
                priority="MEDIUM",
            )
            t4 = Ticket(
                ticket_number="CASE-CRM77-04",
                product_id=seeded["prod_id"],
                category_id=seeded["cat_doc_id"],
                subject="Xin sơ đồ đấu nối đặc thù",
                status="IN_PROGRESS",
                priority="MEDIUM",
            )
            t5 = Ticket(
                ticket_number="CASE-CRM77-05",
                product_id=seeded["prod_id"],
                category_id=seeded["cat_doc_id"],
                subject="Động cơ bốc khói bất thường",
                is_hazard_escalated=True,
                hazard_reason="Bốc khói khi cấp nguồn",
                status="OPEN",
                priority="CRITICAL",
            )
            session.add_all([t2, t3, t4, t5])
            await session.flush()

            session.add_all(
                [
                    CopilotPackage(
                        ticket_id=t2.id,
                        intent="DOCUMENT_REQUEST",
                        case_summary="Xin manual",
                        draft="Đã đính kèm manual.",
                        approval_status="APPROVED",
                        reviewed_by="eng77@songnhat.vn",
                        grounding_score=0.96,
                    ),
                    CopilotPackage(
                        ticket_id=t3.id,
                        intent="SERVICE_PROGRESS",
                        case_summary="Tiến độ bảo hành",
                        draft="Vui lòng gửi mã phiếu.",
                        approval_status="APPROVED",
                        reviewed_by="eng77@songnhat.vn",
                        grounding_score=1.0,
                    ),
                    CopilotPackage(
                        ticket_id=t4.id,
                        intent="DOCUMENT_REQUEST",
                        case_summary="Sơ đồ đặc thù",
                        draft="Bản nháp chưa khớp model.",
                        approval_status="REJECTED",
                        reviewed_by="eng77@songnhat.vn",
                        review_note="Sai đời máy",
                        grounding_score=0.8,
                    ),
                    CopilotPackage(
                        ticket_id=t5.id,
                        intent="TECHNICAL_ESCALATION",
                        case_summary="Cảnh báo khói",
                        draft="Ngắt nguồn khẩn cấp.",
                        approval_status="PENDING",
                        grounding_score=1.0,
                    ),
                ]
            )
            await session.commit()

    asyncio.run(_seed_more_kpi_rows())

    mgr_headers = crm77_env["login_headers"]("mgr77@songnhat.vn", "Mgr77@123")
    for endpoint in ("/api/copilot/kpi", "/api/copilot/stats", "/api/v1/copilot/kpi"):
        assert client.get(endpoint, headers=staff_headers).status_code == 403
        res = client.get(endpoint, headers=mgr_headers)
        assert res.status_code == 200, res.text
        kpi = res.json()
        assert kpi["total_tickets"] == 5
        assert kpi["total_packages"] == 5
        assert kpi["reviewed_packages"] == 4
        assert kpi["approved_packages"] == 3
        assert kpi["rejected_packages"] == 1
        assert kpi["pending_packages"] == 1
        assert kpi["useful_assistance_rate"] == 75.0
        assert kpi["usefulAssistanceRate"] == 75.0
        assert kpi["escalated_tickets"] == 3
        assert kpi["engineer_escalation_rate"] == 60.0
        assert kpi["engineerEscalationRate"] == 60.0
        assert kpi["safety_alert_rate"] == 20.0
        assert kpi["has_review_data"] is True
        assert kpi["has_escalation_data"] is True
