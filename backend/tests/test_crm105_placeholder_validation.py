"""CRM-105 (OPS 07 / SUP 07): Deterministic unresolved placeholder guard tests.

Covers:
1. Detecting all required placeholder forms (`{{...}}`, `[TÊN KHÁCH HÀNG]`, `[MODEL]`,
   `[...]`, `<placeholder>`, `<...>`, `TODO`, `TBD`, `XXX`).
2. Zero false positives on valid engineering symbols/units (F0001, E001, ACS580, M3BP,
   electrical units, comparisons `I < 10A`, `[snippet_id:...]`, `[đã ẩn]`).
3. Enforcing HTTP 409 Conflict with exact unresolved placeholder names on BOTH
   `PATCH /api/v1/copilot/{ticket_id}/approve` and `GET /api/v1/copilot/{ticket_id}/export`
   (including when DB draft is tampered after approval; never returns a PDF).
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
from app.api.v1.camunda_workflow import (
    find_unresolved_placeholders,
    reset_approval_cache,
)
from app.camunda.worker import reset_process_store
from app.main import Base, app, get_db
from app.repositories import revocation_repository, ticket_repository, user_repository
from models import Category, CopilotPackage, KnowledgePassage, Product, Ticket


def test_crm105_placeholder_validator_detects_all_required_patterns():
    dirty_draft = (
        "Kính gửi {{customer_name}}, vui lòng kiểm tra thiết bị [MODEL].\n"
        "Khách hàng: [TÊN KHÁCH HÀNG] - thông tin [...] chưa đủ.\n"
        "Serial: <placeholder>, ngày hẹn: <ngay_hen>, ghi chú: <...>.\n"
        "TODO: bổ sung số hotline.\n"
        "Thông số TBD và mã xác nhận XXX.\n"
    )
    found = find_unresolved_placeholders(dirty_draft)
    assert "{{customer_name}}" in found
    assert "[MODEL]" in found
    assert "[TÊN KHÁCH HÀNG]" in found
    assert "[...]" in found
    assert "<placeholder>" in found
    assert "<ngay_hen>" in found
    assert "<...>" in found
    assert "TODO" in found
    assert "TBD" in found
    assert "XXX" in found


def test_crm105_placeholder_validator_preserves_valid_technical_symbols():
    clean_technical = (
        "Biến tần ABB ACS580 và động cơ M3BP báo mã lỗi F0001 / E001 khi dòng I < 10A "
        "và điện áp 380V / 50Hz / 15kW (nhiệt độ < 45°C, firmware >= v2.4.1).\n"
        "Tham khảo tài liệu [1], mục P3.05 [E001] đơn vị [kW], [VDC], [Hz], trạng thái [STOP] / [IGBT].\n"
        "[snippet_id:SN-PROC-INV-001]\n"
        "Liên hệ support@songnhat.vn (sẽ được che thành [đã ẩn]) và tham chiếu [passage_id:123e4567-e89b-12d3-a456-426614174000]."
    )
    assert find_unresolved_placeholders(clean_technical) == []


@pytest.fixture
def crm105_env(monkeypatch: pytest.MonkeyPatch):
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
                document_code="SD700-UM-CRM105",
                section_number="5.1",
                section_name="Bảo vệ quá dòng E001",
                page_number=62,
                passage_content="Lỗi OC E001 trên biến tần SD700: kiểm tra tải cơ khí và P3.05.",
                is_approved=True,
                approved_at=datetime.now(timezone.utc),
                approved_by="mgr105@songnhat.vn",
                passage_metadata={"version": "v3.0", "status": "current"},
            )
            session.add(passage)
            await session.flush()

            ticket = Ticket(
                ticket_number="CASE-CRM105-01",
                product_id=prod.id,
                category_id=cat.id,
                subject="Biến tần ACS580 báo lỗi F0001 / E001",
                description="Kiểm tra mã lỗi F0001 trên biến tần ACS580 và động cơ M3BP.",
                serial_number="SN-ACS580-105",
                status="OPEN",
                priority="HIGH",
                created_by="staff105@songnhat.vn",
                intended_recipient="khachhang@nhamay.vn",
            )
            session.add(ticket)
            await session.flush()

            pkg = CopilotPackage(
                ticket_id=ticket.id,
                intent="TECHNICAL_ESCALATION",
                case_summary="Lỗi quá dòng F0001 / E001 trên ACS580 & M3BP",
                missing_facts=[],
                citations=[
                    {
                        "passage_id": str(passage.id),
                        "document_name": passage.document_name,
                        "document_code": passage.document_code,
                        "section_number": passage.section_number,
                        "page_number": passage.page_number,
                        "passage_content": passage.passage_content,
                        "version": "v3.0",
                        "status": "current",
                    }
                ],
                next_step="Kiểm tra tải cơ khí",
                draft="Vui lòng kiểm tra biến tần ACS580, động cơ M3BP, mã lỗi F0001/E001 ở 380V 50Hz.",
                draft_response="Vui lòng kiểm tra biến tần ACS580, động cơ M3BP, mã lỗi F0001/E001 ở 380V 50Hz.",
                approval_status="PENDING",
            )
            session.add(pkg)
            await session.commit()
            return {"ticket_id": str(ticket.id)}

    seeded = asyncio.run(_seed())
    register_user("staff105@songnhat.vn", "Staff105@123", "support_agent", "Nhân viên Hỗ trợ")
    register_user("eng105@songnhat.vn", "Eng105@123", "technical_approver", "Kỹ sư Duyệt")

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
        for email in created_emails:
            user_repository._USERS.pop(email, None)
        revocation_repository.reset_all()
        reset_process_store()
        reset_approval_cache()
        asyncio.run(test_engine.dispose())


@pytest.mark.parametrize(
    ("placeholder_snippet", "expected_token"),
    [
        ("Kính gửi {{customer_name}}, vui lòng kiểm tra biến tần.", "{{customer_name}}"),
        ("Kính gửi [TÊN KHÁCH HÀNG], vui lòng kiểm tra biến tần.", "[TÊN KHÁCH HÀNG]"),
        ("Vui lòng cung cấp số serial <placeholder> của biến tần.", "<placeholder>"),
        ("Hướng dẫn kiểm tra quá dòng. TODO: bổ sung số hotline hỗ trợ.", "TODO"),
    ],
)
def test_crm105_blocks_unresolved_placeholders_on_approve_and_export(
    crm105_env, placeholder_snippet: str, expected_token: str
):
    client: TestClient = crm105_env["client"]
    ticket_id = crm105_env["seeded"]["ticket_id"]
    staff_headers = crm105_env["login_headers"]("staff105@songnhat.vn", "Staff105@123")
    eng_headers = crm105_env["login_headers"]("eng105@songnhat.vn", "Eng105@123")

    # 1) Block at PATCH /approve -> 409 Conflict naming the exact unresolved placeholder
    bad_approve = client.patch(
        f"/api/v1/copilot/{ticket_id}/approve",
        headers=eng_headers,
        json={"approved_by": "eng105@songnhat.vn", "draft": placeholder_snippet},
    )
    assert bad_approve.status_code == 409, bad_approve.text
    assert expected_token in bad_approve.json()["detail"]

    # 2) Approve valid technical draft -> tamper DB with placeholder -> block at GET /export (409, no PDF)
    ok_approve = client.patch(
        f"/api/v1/copilot/{ticket_id}/approve",
        headers=eng_headers,
        json={"approved_by": "eng105@songnhat.vn"},
    )
    assert ok_approve.status_code == 200, ok_approve.text

    async def _inject_placeholder():
        async with crm105_env["session_factory"]() as session:
            pkg = await ticket_repository.get_latest_package_for_ticket(session, uuid.UUID(ticket_id))
            pkg.draft = placeholder_snippet
            pkg.draft_response = placeholder_snippet
            await session.commit()

    asyncio.run(_inject_placeholder())

    state = client.get(f"/api/v1/copilot/{ticket_id}/approval", headers=staff_headers).json()
    assert state["can_export"] is False
    assert expected_token in state["unresolved_placeholders"]

    blocked_export = client.get(f"/api/v1/copilot/{ticket_id}/export", headers=staff_headers)
    assert blocked_export.status_code == 409, blocked_export.text
    assert not blocked_export.content.startswith(b"%PDF")
    assert expected_token in blocked_export.json()["detail"]


def test_crm105_clean_technical_draft_approves_and_exports_pdf(crm105_env):
    client: TestClient = crm105_env["client"]
    ticket_id = crm105_env["seeded"]["ticket_id"]
    staff_headers = crm105_env["login_headers"]("staff105@songnhat.vn", "Staff105@123")
    eng_headers = crm105_env["login_headers"]("eng105@songnhat.vn", "Eng105@123")

    res_app = client.patch(
        f"/api/v1/copilot/{ticket_id}/approve",
        headers=eng_headers,
        json={"approved_by": "eng105@songnhat.vn"},
    )
    assert res_app.status_code == 200, res_app.text

    res_exp = client.get(f"/api/v1/copilot/{ticket_id}/export", headers=staff_headers)
    assert res_exp.status_code == 200, res_exp.text
    assert res_exp.content.startswith(b"%PDF-")
