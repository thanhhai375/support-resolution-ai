"""CRM-136 tests: strip internal [passage_id:...] from customer drafts & ensure full Approval/Analyze technical fields.

Covers:
  1. `strip_internal_citation_tags` removes `[passage_id:...]`, `[ref:...]`, inline `passage_id=...`
     cleanly while preserving `[snippet_id:...]` whitelist headers and avoiding FE placeholder false positives.
  2. `POST /api/copilot/analyze`, `POST /api/tickets/{id}/copilot/generate`, and
     `GET /api/v1/copilot/{id}/approval` (plus `/api/tickets/{id}/copilot/approval`) return clean
     drafts free of `[passage_id:...]` while keeping `passage_id` inside `citations`.
  3. Technical fields are always typed & populated: `retrieval_latency_ms`, `generation_latency_ms`,
     `latency_ms`, `source_versions`, `citations[].version`/`revision`, `hold_reason_code`,
     `manual_fallback`, `approval_expires_at`, and `superseded` warnings (`has_superseded_sources`,
     `superseded_sources`, `superseded_warning`, `citations[].supersession_ref`).
"""
from __future__ import annotations

import asyncio
import re
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import app.main as app_main  # noqa: E402
from app.main import Base, app, get_db, register_backend_components  # noqa: E402
from app.api.v1.camunda_workflow import reset_approval_cache  # noqa: E402
from app.camunda.worker import reset_process_store  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.repositories import revocation_repository, user_repository  # noqa: E402
from app.services import auth_service  # noqa: E402
from app.services.copilot_engine import strip_internal_citation_tags  # noqa: E402
from models import Category, CopilotPackage, KnowledgePassage, Product, SystemControl, Ticket, User, UserRole  # noqa: E402

register_backend_components()

# Mirrors frontend/src/services/copilotService.ts `findDraftPlaceholders`
_FE_PLACEHOLDER_RE = re.compile(
    r"\{\{[^{}]*\}\}|\[[^\[\]\r\n]*\]|<[^<>\r\n]*>|\b(?:TODO|TBD)\b",
    re.IGNORECASE,
)


@pytest.fixture()
def crm136_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "crm136_test.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_file.as_posix()}", future=True)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    monkeypatch.setattr(app_main, "AsyncSessionLocal", session_factory)

    async def _init():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_init())
    revocation_repository.reset_all()
    reset_process_store()
    reset_approval_cache()

    users_spec = [
        ("staff136@songnhat.vn", "Staff136@123", UserRole.STAFF, "Staff 136"),
        ("eng136@songnhat.vn", "Eng136@123", UserRole.ENGINEER, "Engineer 136"),
    ]
    created_emails: list[str] = []

    async def _seed_users_and_catalog() -> dict[str, str]:
        async with session_factory() as session:
            for email, raw_pw, role, full_name in users_spec:
                pw_hash = hash_password(raw_pw)
                session.add(
                    User(
                        email=email,
                        hashed_password=pw_hash,
                        full_name=full_name,
                        role=role,
                        is_active=True,
                    )
                )
                user_repository.add_user(
                    email,
                    raw_pw,
                    full_name=full_name,
                    role=auth_service.DB_TO_AUTH_ROLE[role.value],
                )
                created_emails.append(email.lower())

            product = Product(code="DRIVES", name="Biến tần SD700")
            cat_doc = Category(code="DOCUMENT_REQUEST", name="Yêu cầu tài liệu")
            cat_tech = Category(code="TECHNICAL_ESCALATION", name="Chuyển cấp kỹ thuật")
            session.add_all([product, cat_doc, cat_tech])
            await session.flush()

            now = datetime.now(timezone.utc)
            current_passage = KnowledgePassage(
                product_id=product.id,
                document_name="Hướng dẫn cài đặt biến tần SD700",
                document_code="SD700-UM-V3",
                section_number="5.1",
                section_name="Bảo vệ quá dòng E001",
                page_number=62,
                passage_content=(
                    "Lỗi OC E001 trên biến tần SD700: kiểm tra tải cơ khí, "
                    "kiểm tra cáp động cơ và tham số giới hạn dòng P3.05."
                ),
                is_approved=True,
                approved_at=now,
                approved_by="eng136@songnhat.vn",
                passage_metadata={"version": "v3.0", "revision": "Rev 4", "status": "current"},
            )
            replacement_passage = KnowledgePassage(
                product_id=product.id,
                document_name="Hướng dẫn cài đặt biến tần SD700",
                document_code="SD700-ENC-01",
                section_number="7.1",
                section_name="Cài đặt encoder (bản hiện hành)",
                page_number=105,
                passage_content="Encoder ABZ 1024 PPR nối cổng CN5, cấp 5V DC ±5%, P7.00=1.",
                is_approved=True,
                approved_at=now,
                approved_by="eng136@songnhat.vn",
                passage_metadata={"version": "v4.0", "revision": "Revision 4", "status": "current"},
            )
            session.add_all([current_passage, replacement_passage])
            await session.flush()

            superseded_passage = KnowledgePassage(
                product_id=product.id,
                document_name="Hướng dẫn cài đặt biến tần SD700",
                document_code="SD700-ENC-01",
                section_number="7.1",
                section_name="Cài đặt encoder (bản cũ)",
                page_number=102,
                passage_content="[SUPERSEDED] Sơ đồ encoder cũ; xem bản Revision 4 trang 105.",
                is_approved=False,
                approved_at=None,
                passage_metadata={
                    "version": "v3.0",
                    "revision_label": "Revision 3",
                    "status": "superseded",
                    "superseded_by": str(replacement_passage.id),
                    "supersession_ref": str(replacement_passage.id),
                    "supersession_reason": "Revision 4 thay thế sơ đồ encoder cũ tại mục 7.1",
                },
            )
            session.add(superseded_passage)

            ticket = Ticket(
                ticket_number="TK-CRM136-001",
                product_id=product.id,
                category_id=cat_tech.id,
                subject="Biến tần SD700 báo lỗi E001",
                description="Biến tần SD700 (Serial SN-SD700-1001, firmware v3.0) báo lỗi OC E001 khi chạy tải.",
                serial_number="SN-SD700-1001",
                firmware_version="v3.0",
                status="OPEN",
                priority="HIGH",
                created_by="staff136@songnhat.vn",
                intended_recipient="khachhang-136@nhamay.vn",
            )
            session.add(ticket)
            await session.commit()
            return {
                "product_id": str(product.id),
                "cat_doc_id": str(cat_doc.id),
                "cat_tech_id": str(cat_tech.id),
                "ticket_id": str(ticket.id),
                "current_passage_id": str(current_passage.id),
                "superseded_passage_id": str(superseded_passage.id),
                "replacement_passage_id": str(replacement_passage.id),
            }

    seeded = asyncio.run(_seed_users_and_catalog())

    async def _override_get_db():
        async with session_factory() as session:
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
            "session_factory": session_factory,
            "seeded": seeded,
            "login_headers": login_headers,
        }
    finally:
        app.dependency_overrides.pop(get_db, None)
        for email in created_emails:
            user_repository._USERS.pop(email, None)
        revocation_repository.reset_all()
        reset_process_store()
        reset_approval_cache()
        asyncio.run(engine.dispose())


def test_strip_internal_citation_tags_removes_passage_ids_and_preserves_snippet_header():
    raw = (
        "Chào quý khách, theo Hướng dẫn cài đặt biến tần SD700 "
        "(trang 62, [passage_id:c7314aaa-663b-4205-9428-34934250ab5f]): "
        "kiểm tra tải cơ khí và giới hạn dòng P3.05 [ref:QA-1].\n"
        "Đối chiếu thêm ([passage_id:abc-123]) hoặc passage_id=def-456."
    )
    cleaned = strip_internal_citation_tags(raw)
    assert "passage_id" not in cleaned.lower()
    assert "[ref:" not in cleaned.lower()
    assert "(trang 62):" in cleaned
    assert "P3.05." in cleaned
    assert _FE_PLACEHOLDER_RE.findall(cleaned) == []

    # Whitelist [snippet_id:...] header must remain intact verbatim
    whitelist_draft = (
        "[snippet_id:SN-SD700-RESET]\n"
        "Bước 1: Kiểm tra nguồn (trang 15, [passage_id:p-001])."
    )
    cleaned_wl = strip_internal_citation_tags(whitelist_draft)
    assert cleaned_wl.startswith("[snippet_id:SN-SD700-RESET]\n")
    assert "passage_id" not in cleaned_wl.lower()
    assert "(trang 15)." in cleaned_wl


def test_analyze_generate_and_approval_return_clean_draft_and_complete_technical_fields(
    crm136_env, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    client: TestClient = crm136_env["client"]
    seeded = crm136_env["seeded"]
    ticket_id = seeded["ticket_id"]
    staff_headers = crm136_env["login_headers"]("staff136@songnhat.vn", "Staff136@123")
    eng_headers = crm136_env["login_headers"]("eng136@songnhat.vn", "Eng136@123")

    # 1) POST /api/copilot/analyze returns clean draft_response/draft & full metadata
    analyze_res = client.post(
        "/api/copilot/analyze",
        headers=staff_headers,
        json={
            "ticket_id": ticket_id,
            "product_id": seeded["product_id"],
            "ticket_description": (
                "Biến tần SD700 (Serial SN-SD700-1001, firmware v3.0) báo lỗi OC E001 khi chạy tải."
            ),
            "limit": 3,
        },
    )
    assert analyze_res.status_code == 200, analyze_res.text
    analyze_body = analyze_res.json()

    for draft_key in ("draft", "customer_draft", "draft_response", "draft_reply"):
        val = analyze_body.get(draft_key) or ""
        assert "[passage_id:" not in val.lower(), f"Leaked passage_id in {draft_key}: {val}"
        assert "passage_id" not in val.lower(), f"Leaked passage_id in {draft_key}: {val}"
        assert _FE_PLACEHOLDER_RE.findall(val) == [], f"Unexpected placeholder in {draft_key}: {val}"

    assert isinstance(analyze_body["retrieval_latency_ms"], (int, float))
    assert analyze_body["retrieval_latency_ms"] >= 0
    assert isinstance(analyze_body["generation_latency_ms"], (int, float))
    assert analyze_body["generation_latency_ms"] >= 0
    assert isinstance(analyze_body["latency_ms"], (int, float))
    assert analyze_body["citations"], "Expected at least one approved citation"
    assert analyze_body["citations"][0]["passage_id"] == seeded["current_passage_id"]
    assert analyze_body["citations"][0]["version"]
    assert analyze_body["citations"][0]["revision"]
    assert isinstance(analyze_body["source_versions"], dict)
    assert seeded["current_passage_id"] in analyze_body["source_versions"]
    assert "SD700-UM-V3" in analyze_body["source_versions"]
    # CRM-148 / DEMO-03: Both superseded field sets must be unified across /analyze, /generate, and /approval
    assert analyze_body["has_superseded_sources"] == analyze_body["has_superseded_source"]
    if analyze_body["has_superseded_sources"]:
        assert analyze_body["superseded_warning"]
        assert len(analyze_body["superseded_sources"]) == len(analyze_body["superseded_warnings"])
    else:
        assert analyze_body["superseded_warning"] is None

    # 2) GET /api/v1/copilot/{ticket_id}/approval (PENDING) & FE alias return clean draft + full metadata
    for path in (
        f"/api/v1/copilot/{ticket_id}/approval",
        f"/api/tickets/{ticket_id}/copilot/approval",
    ):
        app_res = client.get(path, headers=staff_headers)
        assert app_res.status_code == 200, app_res.text
        body = app_res.json()
        assert "[passage_id:" not in body["draft"].lower()
        assert "[passage_id:" not in body["draft_response"].lower()
        assert _FE_PLACEHOLDER_RE.findall(body["draft"]) == []
        assert isinstance(body["retrieval_latency_ms"], (int, float))
        assert isinstance(body["generation_latency_ms"], (int, float))
        assert isinstance(body["source_versions"], dict) and len(body["source_versions"]) > 0
        assert body["citations"][0]["version"]
        assert body["citations"][0]["revision"]

    # 3) Approve via FE alias PATCH /api/tickets/{id}/copilot/approve -> approval_expires_at & synced versions
    approve_res = client.patch(
        f"/api/tickets/{ticket_id}/copilot/approve",
        headers=eng_headers,
        json={"draft": analyze_body["draft"]},
    )
    assert approve_res.status_code == 200, approve_res.text
    approve_body = approve_res.json()
    assert approve_body["approval_status"] == "APPROVED"
    assert approve_body["approval_expires_at"] is not None
    datetime.fromisoformat(approve_body["approval_expires_at"].replace("Z", "+00:00"))
    assert "SD700-UM-V3" in approve_body["source_versions"]

    approved_state = client.get(f"/api/v1/copilot/{ticket_id}/approval", headers=staff_headers).json()
    assert approved_state["approval_status"] == "APPROVED"
    assert approved_state["approval_expires_at"] is not None
    assert approved_state["can_export"] is True
    assert "[passage_id:" not in approved_state["draft"].lower()


def test_approval_hydrates_legacy_seeded_hold_superseded_and_missing_telemetry_fields(crm136_env):
    client: TestClient = crm136_env["client"]
    session_factory = crm136_env["session_factory"]
    seeded = crm136_env["seeded"]
    staff_headers = crm136_env["login_headers"]("staff136@songnhat.vn", "Staff136@123")

    async def _seed_edge_tickets() -> tuple[str, str, str]:
        async with session_factory() as session:
            now = datetime.now(timezone.utc)

            # A) DEMO-03 style PENDING HOLD package citing a superseded passage + legacy [passage_id:...] + NULL split latencies
            t_sup = Ticket(
                ticket_number="TK-CRM136-SUP",
                product_id=uuid.UUID(seeded["product_id"]),
                category_id=uuid.UUID(seeded["cat_doc_id"]),
                subject="DEMO-03 Manual SD700 bị superseded",
                description="Khách hỏi encoder SD700 theo bản cũ Revision 3.",
                status="OPEN",
                priority="HIGH",
                created_by="staff136@songnhat.vn",
            )
            # B) DEMO-04 style HOLD package missing hold_reason_code & manual_fallback
            t_hold = Ticket(
                ticket_number="TK-CRM136-HOLD",
                product_id=uuid.UUID(seeded["product_id"]),
                category_id=uuid.UUID(seeded["cat_tech_id"]),
                subject="DEMO-04 SD700 thiếu sơ đồ đấu nối encoder & bảng thông số 22 kW",
                description="Khách cần sơ đồ đấu nối encoder và bảng thông số 22 kW SD700.",
                status="OPEN",
                priority="HIGH",
                created_by="staff136@songnhat.vn",
            )
            # C) Legacy APPROVED package missing approval_expires_at & reviewed_at (only updated_at)
            t_leg = Ticket(
                ticket_number="TK-CRM136-LEG",
                product_id=uuid.UUID(seeded["product_id"]),
                category_id=uuid.UUID(seeded["cat_doc_id"]),
                subject="Legacy approved ticket",
                description="Biến tần SD700 lỗi E001",
                status="RESOLVED",
                priority="MEDIUM",
                created_by="staff136@songnhat.vn",
            )
            session.add_all([t_sup, t_hold, t_leg])
            await session.flush()

            session.add(
                CopilotPackage(
                    ticket_id=t_sup.id,
                    intent="DOCUMENT_REQUEST",
                    case_summary="QA DEMO-03 — Manual cần bản hiện hành",
                    citations=[
                        {
                            "passage_id": seeded["superseded_passage_id"],
                            "document_title": "Hướng dẫn cài đặt biến tần SD700",
                            "document_code": "SD700-ENC-01",
                            "page_number": 102,
                            "content_snippet": "[SUPERSEDED] Sơ đồ cũ.",
                            "section": "7.1",
                            "version": "v3.0",
                            "status": "superseded",
                        }
                    ],
                    draft=f"Theo SD700 (trang 102, [passage_id:{seeded['superseded_passage_id']}]): kiểm tra bản mới.",
                    draft_response=f"Theo SD700 (trang 102, [passage_id:{seeded['superseded_passage_id']}]): kiểm tra bản mới.",
                    approval_status="Pending",
                    package_status="HOLD",
                    hold_reason="Giữ ca (DEMO-03): Xác nhận revision tài liệu khách đang dùng",
                    hold_reason_code=None,
                    manual_fallback=None,
                    retrieval_latency_ms=None,
                    generation_latency_ms=None,
                    latency_ms=350.5,
                    source_versions={},
                    outcome_status="draft",
                )
            )
            session.add(
                CopilotPackage(
                    ticket_id=t_hold.id,
                    intent="TECHNICAL_ESCALATION",
                    case_summary="QA DEMO-04 — Thiếu sơ đồ encoder",
                    citations=[],
                    draft="Hiện chưa có sơ đồ đấu nối encoder gốc trong kho tri thức.",
                    draft_response="Hiện chưa có sơ đồ đấu nối encoder gốc trong kho tri thức.",
                    approval_status="Pending",
                    package_status="HOLD",
                    hold_reason="Giữ ca (DEMO-04): Sơ đồ đấu nối encoder gốc của SD700",
                    hold_reason_code=None,
                    manual_fallback=None,
                    retrieval_latency_ms=95,
                    generation_latency_ms=0,
                    latency_ms=95.0,
                    source_versions={},
                    outcome_status="draft",
                )
            )
            session.add(
                CopilotPackage(
                    ticket_id=t_leg.id,
                    intent="DOCUMENT_REQUEST",
                    case_summary="Legacy approved",
                    citations=[
                        {
                            "passage_id": seeded["current_passage_id"],
                            "document_title": "Hướng dẫn cài đặt biến tần SD700",
                            "document_code": "SD700-UM-V3",
                            "page_number": 62,
                            "content_snippet": "Lỗi OC E001.",
                            "version": "v3.0",
                            "status": "current",
                        }
                    ],
                    draft="Chào quý khách, vui lòng kiểm tra tham số P3.05.",
                    draft_response="Chào quý khách, vui lòng kiểm tra tham số P3.05.",
                    approval_status="APPROVED",
                    reviewed_by="eng136@songnhat.vn",
                    reviewed_at=None,
                    approval_expires_at=None,
                    package_status="COMPLETED",
                    retrieval_latency_ms=None,
                    generation_latency_ms=None,
                    latency_ms=220.0,
                    source_versions={"SD700-UM-V3": "v3.0 (rev Rev 4)"},
                    outcome_status="approved",
                    created_at=now,
                    updated_at=now,
                )
            )
            await session.commit()
            return str(t_sup.id), str(t_hold.id), str(t_leg.id)

    sup_tid, hold_tid, leg_tid = asyncio.run(_seed_edge_tickets())

    # A) Superseded package: clean draft, live supersession_ref, superseded_warning, split latencies, source_versions, HOLD metadata
    res_sup = client.get(f"/api/v1/copilot/{sup_tid}/approval", headers=staff_headers)
    assert res_sup.status_code == 200, res_sup.text
    sup_body = res_sup.json()
    assert "[passage_id:" not in sup_body["draft"].lower()
    assert sup_body["retrieval_latency_ms"] == 0.0
    assert sup_body["generation_latency_ms"] == 350.5
    assert sup_body["latency_ms"] == 350.5
    assert sup_body["hold_reason_code"] == "SUPERSEDED_SOURCE_DETECTED"
    assert sup_body["manual_fallback"] and sup_body["manual_fallback"]["search_keywords"]
    assert sup_body["manual_fallback"]["response_template"]
    assert sup_body["source_versions"]
    assert sup_body["citations"][0]["status"] == "superseded"
    assert sup_body["citations"][0]["revision"] == "Revision 3"
    assert sup_body["citations"][0]["supersession_ref"] == seeded["replacement_passage_id"]
    assert sup_body["has_superseded_sources"] is True
    assert len(sup_body["superseded_sources"]) == 1
    assert sup_body["superseded_warning"] is not None
    assert seeded["replacement_passage_id"] in sup_body["superseded_warning"]

    # B) DEMO-04 HOLD package: inferred hold_reason_code & hydrated manual_fallback
    res_hold = client.get(f"/api/v1/copilot/{hold_tid}/approval", headers=staff_headers)
    assert res_hold.status_code == 200, res_hold.text
    hold_body = res_hold.json()
    assert hold_body["status"] == "HOLD"
    assert hold_body["hold_reason_code"] == "MISSING_REQUIRED_TECHNICAL_DATA"
    assert isinstance(hold_body["manual_fallback"], dict)
    assert len(hold_body["manual_fallback"]["search_keywords"]) > 0
    assert bool(hold_body["manual_fallback"]["response_template"].strip())
    assert hold_body["retrieval_latency_ms"] == 95.0
    assert hold_body["generation_latency_ms"] == 0.0

    # C) Legacy APPROVED package: fallback approval_expires_at & split latencies never null
    res_leg = client.get(f"/api/v1/copilot/{leg_tid}/approval", headers=staff_headers)
    assert res_leg.status_code == 200, res_leg.text
    leg_body = res_leg.json()
    assert leg_body["approval_status"] == "APPROVED"
    assert leg_body["approval_expires_at"] is not None
    datetime.fromisoformat(leg_body["approval_expires_at"].replace("Z", "+00:00"))
    assert leg_body["retrieval_latency_ms"] == 0.0
    assert leg_body["generation_latency_ms"] == 220.0
    assert leg_body["citations"][0]["version"] == "v3.0"
    assert leg_body["citations"][0]["revision"] == "Rev 4"


def test_fe_ticket_generate_endpoint_strips_passage_id_and_populates_source_versions(
    crm136_env, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    client: TestClient = crm136_env["client"]
    seeded = crm136_env["seeded"]
    ticket_id = seeded["ticket_id"]
    staff_headers = crm136_env["login_headers"]("staff136@songnhat.vn", "Staff136@123")

    gen_res = client.post(
        f"/api/tickets/{ticket_id}/copilot/generate",
        headers=staff_headers,
        json={
            "ticket_description": (
                "Biến tần SD700 (Serial SN-SD700-1001, firmware v3.0) báo lỗi OC E001 khi chạy tải."
            ),
            "product_id": seeded["product_id"],
            "limit": 3,
        },
    )
    assert gen_res.status_code == 200, gen_res.text
    gen_body = gen_res.json()
    for draft_key in ("draft", "customer_draft", "draft_response", "draft_reply"):
        val = gen_body.get(draft_key) or ""
        assert "[passage_id:" not in val.lower()
        assert "passage_id" not in val.lower()
        assert _FE_PLACEHOLDER_RE.findall(val) == []
    assert isinstance(gen_body["retrieval_latency_ms"], (int, float))
    assert isinstance(gen_body["generation_latency_ms"], (int, float))
    assert seeded["current_passage_id"] in gen_body["source_versions"]
    assert gen_body["citations"][0]["version"]
    assert gen_body["citations"][0]["revision"]


def test_fe_generate_endpoint_enforces_http_503_when_kill_switch_disabled(crm136_env):
    client: TestClient = crm136_env["client"]
    session_factory = crm136_env["session_factory"]
    ticket_id = crm136_env["seeded"]["ticket_id"]
    staff_headers = crm136_env["login_headers"]("staff136@songnhat.vn", "Staff136@123")

    async def _disable_ai() -> None:
        async with session_factory() as session:
            ctrl = await session.get(SystemControl, "ai_generation_enabled")
            if ctrl is None:
                session.add(
                    SystemControl(
                        control_key="ai_generation_enabled",
                        is_enabled=False,
                        reason="SEC-08 maintenance lock",
                        updated_by="admin@songnhat.vn",
                    )
                )
            else:
                ctrl.is_enabled = False
                ctrl.reason = "SEC-08 maintenance lock"
            await session.commit()

    asyncio.run(_disable_ai())

    res = client.post(
        f"/api/tickets/{ticket_id}/copilot/generate",
        headers=staff_headers,
        json={"ticket_description": "Biến tần SD700 báo lỗi E001", "limit": 3},
    )
    assert res.status_code == 503, res.text
    detail = res.json()["detail"]
    assert detail["code"] == "AI_EMERGENCY_DISABLED"
    assert detail["status"] == "HOLD"
    assert "SEC-08 maintenance lock" in detail["reason"]
    assert detail["manual_fallback"]["path"] == "/api/knowledge"


def test_knowledge_passages_api_returns_consistent_revision_status_and_supersession_ref(crm136_env):
    client: TestClient = crm136_env["client"]
    seeded = crm136_env["seeded"]
    staff_headers = crm136_env["login_headers"]("staff136@songnhat.vn", "Staff136@123")

    res_cur = client.get(
        f"/api/knowledge/passages/{seeded['current_passage_id']}",
        headers=staff_headers,
    )
    assert res_cur.status_code == 200, res_cur.text
    cur_body = res_cur.json()
    assert cur_body["version"] == "v3.0"
    assert cur_body["revision"] == "Rev 4"
    assert cur_body["status"] == "current"
    assert cur_body["citation"]["revision"] == "Rev 4"
    assert cur_body["citation"]["status"] == "current"

    res_sup = client.get(
        f"/api/knowledge/passages/{seeded['superseded_passage_id']}",
        headers=staff_headers,
    )
    assert res_sup.status_code == 200, res_sup.text
    sup_body = res_sup.json()
    assert sup_body["version"] == "v3.0"
    assert sup_body["revision"] == "Revision 3"
    assert sup_body["status"] == "superseded"
    assert sup_body["supersession_ref"] == seeded["replacement_passage_id"]
    assert sup_body["citation"]["supersession_ref"] == seeded["replacement_passage_id"]


def test_approval_no_store_hold_fallbacks_and_approve_strips_passage_id(crm136_env):
    client: TestClient = crm136_env["client"]
    session_factory = crm136_env["session_factory"]
    seeded = crm136_env["seeded"]
    staff_headers = crm136_env["login_headers"]("staff136@songnhat.vn", "Staff136@123")
    eng_headers = crm136_env["login_headers"]("eng136@songnhat.vn", "Eng136@123")

    async def _seed_minimal_hold_and_pending() -> tuple[str, str]:
        async with session_factory() as session:
            t_hold = Ticket(
                ticket_number="TK-CRM136-MIN-HOLD",
                product_id=uuid.UUID(seeded["product_id"]),
                category_id=uuid.UUID(seeded["cat_tech_id"]),
                subject="HOLD thiếu hold_reason và next_step",
                description="Thiếu thông tin kỹ thuật",
                status="OPEN",
                priority="MEDIUM",
                created_by="staff136@songnhat.vn",
            )
            t_app = Ticket(
                ticket_number="TK-CRM136-STRIP-APP",
                product_id=uuid.UUID(seeded["product_id"]),
                category_id=uuid.UUID(seeded["cat_doc_id"]),
                subject="Approve strip passage_id",
                description="Biến tần SD700 lỗi E001",
                status="OPEN",
                priority="MEDIUM",
                created_by="staff136@songnhat.vn",
            )
            session.add_all([t_hold, t_app])
            await session.flush()
            session.add(
                CopilotPackage(
                    ticket_id=t_hold.id,
                    intent="TECHNICAL_ESCALATION",
                    case_summary="HOLD thiếu trường",
                    citations=[],
                    next_step=None,
                    draft="Gói đang tạm giữ.",
                    draft_response="Gói đang tạm giữ.",
                    approval_status="Pending",
                    package_status="HOLD",
                    hold_reason=None,
                    hold_reason_code=None,
                    manual_fallback=None,
                    outcome_status="draft",
                )
            )
            session.add(
                CopilotPackage(
                    ticket_id=t_app.id,
                    intent="DOCUMENT_REQUEST",
                    case_summary="Approve strip test",
                    citations=[
                        {
                            "passage_id": seeded["current_passage_id"],
                            "document_title": "Hướng dẫn cài đặt biến tần SD700",
                            "document_code": "SD700-UM-V3",
                            "page_number": 62,
                            "content_snippet": "Lỗi OC E001.",
                            "version": "v3.0",
                            "revision": "Rev 4",
                            "status": "current",
                        }
                    ],
                    draft="Chào quý khách, vui lòng kiểm tra P3.05.",
                    draft_response="Chào quý khách, vui lòng kiểm tra P3.05.",
                    approval_status="Pending",
                    package_status="COMPLETED",
                    outcome_status="draft",
                )
            )
            await session.commit()
            return str(t_hold.id), str(t_app.id)

    hold_tid, app_tid = asyncio.run(_seed_minimal_hold_and_pending())

    for path in (
        f"/api/v1/copilot/{hold_tid}/approval",
        f"/api/tickets/{hold_tid}/copilot/approval",
    ):
        res_hold = client.get(path, headers=staff_headers)
        assert res_hold.status_code == 200, res_hold.text
        assert res_hold.headers.get("cache-control") == "no-store"
        body = res_hold.json()
        assert body["hold_reason"]
        assert body["hold_reason_code"] == "HOLD_POLICY_TRIGGERED"
        assert body["next_step"]
        assert body["manual_fallback"]["search_keywords"]
        assert body["manual_fallback"]["response_template"]

    # Approving via /api/v1/copilot/{id}/approve strips any residual [passage_id:...]
    res_app = client.patch(
        f"/api/v1/copilot/{app_tid}/approve",
        headers=eng_headers,
        json={
            "approved_by": "eng136@songnhat.vn",
            "draft": f"Theo SD700 (trang 62, [passage_id:{seeded['current_passage_id']}]): kiểm tra P3.05.",
        },
    )
    assert res_app.status_code == 200, res_app.text
    after = client.get(f"/api/v1/copilot/{app_tid}/approval", headers=staff_headers).json()
    assert "[passage_id:" not in after["draft"].lower()
    assert "(trang 62):" in after["draft"]


def test_db_writer_rollback_sets_db_available_false_and_ingestion_returns_finished_at(
    crm136_env, monkeypatch: pytest.MonkeyPatch
):
    from app.ingestion import db_writer
    from app.ingestion.validator import BatchReport

    class _FailingCursor:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, *args, **kwargs):
            raise RuntimeError("simulated SQL rollback")

    class _FailingConn:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def cursor(self):
            return _FailingCursor()

        def close(self):
            pass

    monkeypatch.setattr(db_writer, "_get_conn", lambda: _FailingConn())
    report = BatchReport(
        batch_id="BATCH-ROLLBACK",
        source_file="cases_and_events.csv",
        import_type="increment",
        started_at=datetime.now(timezone.utc),
        finished_at=datetime.now(timezone.utc),
    )
    wr = db_writer.write_batch_to_db(report)
    assert wr.db_available is False
    assert wr.inserted_rows == 0
    assert wr.quarantined_rows == 0
    assert any("simulated SQL rollback" in e for e in wr.errors)

    # Verify POST /api/v1/ingestion/upload returns ISO-8601 finished_at & GET /stats has no-store (ADMIN/MANAGER RBAC)
    from app.core.config import settings
    from app.core.security import create_access_token

    client: TestClient = crm136_env["client"]
    admin_headers = {"Authorization": f"Bearer {create_access_token(settings.seed_admin_email)}"}
    csv_bytes = (
        "event_id,case_key,account_key,product_code,serial_number,event_author_role,"
        "original_text,event_time,is_customer_report,batch_id,record_version,owner,"
        "access_label,permitted_audience\n"
    ).encode("utf-8")
    up_res = client.post(
        "/api/v1/ingestion/upload",
        files={"file": ("cases_and_events.csv", csv_bytes, "text/csv")},
        data={"import_type": "increment", "batch_id": "BATCH-CRM136-TS"},
        headers=admin_headers,
    )
    assert up_res.status_code == 200, up_res.text
    up_body = up_res.json()
    assert up_body["finished_at"] is not None
    datetime.fromisoformat(up_body["finished_at"].replace("Z", "+00:00"))
    assert up_body["db_available"] is False  # because _get_conn failed & rolled back

    stats_res = client.get(
        "/api/v1/ingestion/stats",
        params={"source_file": "cases_and_events.csv"},
        headers=admin_headers,
    )
    assert stats_res.status_code == 200
    assert stats_res.headers.get("cache-control") == "no-store"


