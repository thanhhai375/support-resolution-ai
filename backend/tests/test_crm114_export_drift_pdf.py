"""CRM-114 (REV 02 / REV 03 / REV 07 / SEC 04 / OPS 05 / OPS 07) tests.

Covers:
1. Vietnamese Unicode PDF rendering (regular + bold font family) & clean PDF metadata.
2. Re-approve syncs `citations` & `source_versions` from live DB passages (replaces superseded).
3. Source Version Drift (`version`, `revision`, `superseded`) persists `invalidation_reason = 'SOURCE_VERSION_CHANGED'`
   and blocks export with HTTP 409 Conflict listing drifted sources.
4. 1-business-day expiration skips Sat/Sun including Vietnam UTC+7 Friday morning boundary.
5. Export revocation checks run BEFORE pending-approval check so revoked source/case/user returns
   consistent HTTP 403 Forbidden for BOTH `PENDING` and `APPROVED` packages.
"""
from __future__ import annotations

import asyncio
import io
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.main as app_main
from app.api.v1.camunda_workflow import _build_customer_pdf, reset_approval_cache
from app.camunda.worker import reset_process_store
from app.main import Base, app, get_db
from app.repositories import revocation_repository, ticket_repository, user_repository
from models import Category, CopilotPackage, KnowledgePassage, Product, Ticket


def test_crm114_pdf_renders_vietnamese_unicode_and_clean_metadata():
    ticket = SimpleNamespace(
        ticket_number="TK-20261213-VN01",
        id="ticket-vn-01",
        subject="Sự cố quá dòng biến tần tại xưởng sản xuất",
    )
    package = SimpleNamespace(
        draft_response=(
            "Kính gửi Quý khách hàng, vui lòng kiểm tra tải cơ khí và cài đặt ngưỡng bảo vệ dòng "
            "định mức tại thông số P3.05 trên biến tần SD700.\n"
            "Đảm bảo ngắt nguồn điện hoàn toàn trước khi kiểm tra tiếp điểm ắc quy."
        ),
        draft="",
        citations=[
            {
                "document_name": "Hướng dẫn vận hành biến tần SD700",
                "document_code": "SD700-UM-V3",
                "section_number": "5.1",
                "page_number": 62,
                "passage_content": "Kiểm tra giới hạn dòng bảo vệ E001 trên bảng điều khiển.",
            }
        ],
    )
    pdf_bytes = _build_customer_pdf(ticket, package, "Nguyễn Văn Đạt")
    assert pdf_bytes.startswith(b"%PDF-")

    reader = PdfReader(io.BytesIO(pdf_bytes))
    extracted = "\n".join(page.extract_text() or "" for page in reader.pages)

    assert "PHẢN HỒI HỖ TRỢ KỸ THUẬT CHÍNH THỨC" in extracted
    assert "Mã Ticket:" in extracted
    assert "Tiêu đề:" in extracted
    assert "Sự cố quá dòng biến tần tại xưởng sản xuất" in extracted
    assert "ngưỡng bảo vệ dòng" in extracted
    assert "Kỹ sư phê duyệt:" in extracted
    assert "Nguyễn Văn Đạt" in extracted

    meta = {str(k): str(v) for k, v in (reader.metadata or {}).items()}
    assert meta.get("/Author") == "SongNhat Technical Support"
    assert "TK-20261213-VN01" in meta.get("/Title", "")
    assert meta.get("/Subject") == "Official Technical Support Response"
    assert meta.get("/Creator") == "SongNhat Support System"
    assert meta.get("/Keywords")

    blob = " ".join(meta.values()).lower()
    for forbidden in ("@", "internal", "secret", "prompt", "passage_id", "c:\\", "/home/", "/root/"):
        assert forbidden not in blob, f"PDF metadata leaked '{forbidden}': {meta}"


def test_crm114_add_business_days_skips_weekend_in_utc_and_vietnam_tz():
    fri_utc = datetime(2026, 12, 11, 15, 0, tzinfo=timezone.utc)
    assert ticket_repository.compute_approval_expiry(fri_utc) == datetime(2026, 12, 14, 15, 0, tzinfo=timezone.utc)

    vn_tz = timezone(timedelta(hours=7))
    fri_vn_early = datetime(2026, 12, 11, 6, 0, tzinfo=vn_tz)
    expected_mon_vn = datetime(2026, 12, 14, 6, 0, tzinfo=vn_tz).astimezone(timezone.utc)
    assert ticket_repository.compute_approval_expiry(fri_vn_early) == expected_mon_vn

    sun_utc = datetime(2026, 12, 13, 10, 0, tzinfo=timezone.utc)
    assert ticket_repository.compute_approval_expiry(sun_utc) == datetime(2026, 12, 14, 10, 0, tzinfo=timezone.utc)


@pytest.fixture
def crm114_env(monkeypatch: pytest.MonkeyPatch):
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
                document_code="SD700-UM-CRM114",
                section_number="5.1",
                section_name="Bảo vệ quá dòng E001",
                page_number=62,
                passage_content="Lỗi OC E001 trên biến tần SD700: kiểm tra tải cơ khí và P3.05.",
                is_approved=True,
                approved_at=datetime.now(timezone.utc),
                approved_by="mgr114@songnhat.vn",
                passage_metadata={"version": "v3.0", "revision": "Rev A", "status": "current"},
            )
            session.add(passage)
            await session.flush()

            ticket = Ticket(
                ticket_number="CASE-CRM114-01",
                product_id=prod.id,
                category_id=cat.id,
                subject="Biến tần SD700 báo lỗi E001",
                description="Khách hàng báo biến tần SD700 báo lỗi quá dòng E001.",
                serial_number="SN-SD700-114",
                status="OPEN",
                priority="HIGH",
                created_by="staff114@songnhat.vn",
                intended_recipient="khachhang@nhamay.vn",
            )
            session.add(ticket)
            await session.flush()

            pkg = CopilotPackage(
                ticket_id=ticket.id,
                intent="TECHNICAL_ESCALATION",
                case_summary="Lỗi quá dòng E001 trên SD700",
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
                        "revision": "Rev A",
                        "status": "current",
                    }
                ],
                next_step="Kiểm tra tải cơ khí",
                draft="Chào quý khách, vui lòng kiểm tra tải cơ khí và thông số P3.05 cho biến tần SD700.",
                draft_response="Chào quý khách, vui lòng kiểm tra tải cơ khí và thông số P3.05 cho biến tần SD700.",
                approval_status="PENDING",
            )
            session.add(pkg)
            await session.commit()
            return {
                "ticket_id": str(ticket.id),
                "ticket_number": ticket.ticket_number,
                "product_id": str(prod.id),
                "passage_id": str(passage.id),
                "document_code": passage.document_code,
            }

    seeded = asyncio.run(_seed())
    register_user("staff114@songnhat.vn", "Staff114@123", "support_agent", "Nhân viên Hỗ trợ")
    register_user("eng114@songnhat.vn", "Eng114@123", "technical_approver", "Nguyễn Văn Kỹ Sư")
    register_user("mgr114@songnhat.vn", "Mgr114@123", "knowledge_steward", "Quản lý Tri thức")
    register_user("admin114@songnhat.vn", "Admin114@123", "administrator", "Quản trị Hệ thống")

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


def test_crm114_source_version_drift_persists_invalidation_and_reapprove_syncs_citations(crm114_env):
    client: TestClient = crm114_env["client"]
    ticket_id = crm114_env["seeded"]["ticket_id"]
    passage_id = crm114_env["seeded"]["passage_id"]
    product_id = crm114_env["seeded"]["product_id"]
    doc_code = crm114_env["seeded"]["document_code"]
    staff_headers = crm114_env["login_headers"]("staff114@songnhat.vn", "Staff114@123")
    eng_headers = crm114_env["login_headers"]("eng114@songnhat.vn", "Eng114@123")

    res_app = client.patch(
        f"/api/v1/copilot/{ticket_id}/approve",
        headers=eng_headers,
        json={"approved_by": "eng114@songnhat.vn"},
    )
    assert res_app.status_code == 200, res_app.text
    assert res_app.json()["source_versions"][doc_code] == "v3.0 (rev Rev A)"
    assert client.get(f"/api/v1/copilot/{ticket_id}/export", headers=staff_headers).status_code == 200

    # A) Update revision (Rev A -> Rev B) -> 409 SOURCE_VERSION_CHANGED & persisted in DB
    async def _bump_revision():
        async with crm114_env["session_factory"]() as session:
            kp = await session.get(KnowledgePassage, uuid.UUID(passage_id))
            kp.passage_metadata = {"version": "v3.0", "revision": "Rev B", "status": "current"}
            await session.commit()

    asyncio.run(_bump_revision())
    drift_res = client.get(f"/api/v1/copilot/{ticket_id}/export", headers=staff_headers)
    assert drift_res.status_code == 409, drift_res.text
    assert "SOURCE_VERSION_CHANGED" in drift_res.json()["detail"]
    assert "Rev B" in drift_res.json()["detail"]

    async def _read_invalidation_reason():
        async with crm114_env["session_factory"]() as session:
            pkg = await ticket_repository.get_latest_package_for_ticket(session, uuid.UUID(ticket_id))
            return pkg.invalidation_reason

    assert asyncio.run(_read_invalidation_reason()) == "SOURCE_VERSION_CHANGED"

    # Re-approve syncs citations & source_versions to Rev B
    reapp_1 = client.patch(
        f"/api/v1/copilot/{ticket_id}/approve",
        headers=eng_headers,
        json={"approved_by": "eng114@songnhat.vn"},
    )
    assert reapp_1.status_code == 200, reapp_1.text
    assert reapp_1.json()["source_versions"][doc_code] == "v3.0 (rev Rev B)"
    assert reapp_1.json()["citations"][0]["revision"] == "Rev B"
    assert client.get(f"/api/v1/copilot/{ticket_id}/export", headers=staff_headers).status_code == 200

    # B) Supersede passage & insert newer active replacement (v5.0)
    async def _supersede_and_replace() -> str:
        async with crm114_env["session_factory"]() as session:
            old_kp = await session.get(KnowledgePassage, uuid.UUID(passage_id))
            old_kp.passage_metadata = {"version": "v3.0", "revision": "Rev B", "status": "superseded"}
            new_kp = KnowledgePassage(
                product_id=uuid.UUID(product_id),
                document_name="Hướng dẫn cài đặt biến tần SD700 (Bản mới)",
                document_code=doc_code,
                section_number="5.1",
                section_name="Bảo vệ quá dòng E001 cập nhật",
                page_number=64,
                passage_content="Lỗi OC E001 bản v5.0: kiểm tra tải cơ khí, P3.05 và cảm biến dòng.",
                is_approved=True,
                approved_at=datetime.now(timezone.utc),
                approved_by="mgr114@songnhat.vn",
                passage_metadata={"version": "v5.0", "status": "current"},
            )
            session.add(new_kp)
            await session.commit()
            return str(new_kp.id)

    new_passage_id = asyncio.run(_supersede_and_replace())

    sup_block = client.get(f"/api/v1/copilot/{ticket_id}/export", headers=staff_headers)
    assert sup_block.status_code == 409, sup_block.text
    assert "SOURCE_VERSION_CHANGED" in sup_block.json()["detail"]
    assert asyncio.run(_read_invalidation_reason()) == "SOURCE_VERSION_CHANGED"

    # Re-approve replaces superseded citation with v5.0
    reapp_2 = client.patch(
        f"/api/v1/copilot/{ticket_id}/approve",
        headers=eng_headers,
        json={"approved_by": "eng114@songnhat.vn"},
    )
    assert reapp_2.status_code == 200, reapp_2.text
    synced_cits = reapp_2.json()["citations"]
    assert len(synced_cits) == 1
    assert synced_cits[0]["passage_id"] == new_passage_id
    assert synced_cits[0]["version"] == "v5.0"
    assert reapp_2.json()["source_versions"][new_passage_id] == "v5.0"
    assert client.get(f"/api/v1/copilot/{ticket_id}/export", headers=staff_headers).status_code == 200


def test_crm114_revocation_returns_403_consistently_for_pending_and_approved(crm114_env):
    client: TestClient = crm114_env["client"]
    ticket_id = crm114_env["seeded"]["ticket_id"]
    doc_code = crm114_env["seeded"]["document_code"]
    staff_headers = crm114_env["login_headers"]("staff114@songnhat.vn", "Staff114@123")
    eng_headers = crm114_env["login_headers"]("eng114@songnhat.vn", "Eng114@123")
    admin_headers = crm114_env["login_headers"]("admin114@songnhat.vn", "Admin114@123")

    # 1) Baseline PENDING (no revocation) -> 409 Conflict
    assert client.get(f"/api/v1/copilot/{ticket_id}/export", headers=staff_headers).status_code == 409

    # 2) PENDING + source revoked -> 403 Forbidden
    assert client.post(
        "/api/auth/revocations",
        headers=admin_headers,
        json={"target_type": "source", "target_id": doc_code, "reason": "OPS 05 pending revoke"},
    ).status_code == 200
    pending_revoked_src = client.get(f"/api/v1/copilot/{ticket_id}/export", headers=staff_headers)
    assert pending_revoked_src.status_code == 403, pending_revoked_src.text
    assert not pending_revoked_src.content.startswith(b"%PDF")

    # 3) PENDING + case revoked -> 403 Forbidden
    client.post("/api/auth/revocations/restore", headers=admin_headers, json={"target_type": "source", "target_id": doc_code})
    client.post(
        "/api/auth/revocations",
        headers=admin_headers,
        json={"target_type": "case", "target_id": ticket_id, "reason": "OPS 05 pending case revoke"},
    )
    assert client.get(f"/api/v1/copilot/{ticket_id}/export", headers=staff_headers).status_code == 403

    # 4) APPROVED + source revoked -> 403 Forbidden
    client.post("/api/auth/revocations/restore", headers=admin_headers, json={"target_type": "case", "target_id": ticket_id})
    assert client.patch(
        f"/api/v1/copilot/{ticket_id}/approve",
        headers=eng_headers,
        json={"approved_by": "eng114@songnhat.vn"},
    ).status_code == 200
    client.post(
        "/api/auth/revocations",
        headers=admin_headers,
        json={"target_type": "source", "target_id": doc_code, "reason": "OPS 05 approved revoke"},
    )
    approved_revoked_src = client.get(f"/api/v1/copilot/{ticket_id}/export", headers=staff_headers)
    assert approved_revoked_src.status_code == 403, approved_revoked_src.text
    assert not approved_revoked_src.content.startswith(b"%PDF")
