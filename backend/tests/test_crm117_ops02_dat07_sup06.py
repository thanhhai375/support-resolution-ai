"""Automated Acceptance & Integration Tests for CRM-117 (subtask of CRM-110):
1. OPS 02: Split Retrieval / Generation Latency (`retrieval_latency_ms`, `generation_latency_ms`, `latency_ms`)
   persisted in `copilot_packages` and returned in `telemetry` object of API response.
2. DAT 07: Pre-generation recipient-disclosable context filtering (`build_disclosable_customer_context`)
   and post-check leak scrubbing (`post_check_customer_draft`), keeping `internal_summary` strictly for staff.
3. SUP 06: Commercial & Warranty Commitment Guard across all 7 categories (VI accented, VI unaccented, EN)
   both without structured approved decision (collect proof & route to owner) and with structured approved decision
   (restate exact decision + mandatory `decision_date` + `decision_source`).
"""
from __future__ import annotations

import asyncio
import json
import re
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

import app.main as app_main
from app.api.v1.camunda_workflow import reset_approval_cache
from app.camunda.worker import reset_process_store
from app.core.security import create_access_token
from app.main import app
from app.repositories import copilot_repository, revocation_repository, user_repository
from app.schemas.copilot import CitationItem
from app.services.copilot_engine import (
    build_disclosable_customer_context,
    detect_commercial_commitment_request,
    run_copilot_pipeline,
)
from models import Category, CopilotPackage, KnowledgePassage, Product

MIGRATION_011 = BACKEND_DIR / "migrations" / "011_add_customer_context_and_commitment_columns.sql"


@pytest.fixture
def crm117_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Isolated file-backed SQLite database in pytest tmp_path + authenticated TestClient(app)."""
    db_file = tmp_path / "crm117_test.sqlite3"
    sqlite_sync_url = f"sqlite:///{db_file.as_posix()}"
    sqlite_async_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"

    monkeypatch.setenv("DATABASE_URL", sqlite_sync_url)
    monkeypatch.setenv("REVOCATION_DATABASE_URL", sqlite_sync_url)
    monkeypatch.setenv("CAMUNDA_URL", "")
    monkeypatch.setenv("GEMINI_API_KEY", "")

    copilot_repository.clear_engine_cache()
    copilot_repository.configure_database_url(sqlite_sync_url)
    revocation_repository.clear_engine_cache()
    revocation_repository.configure_database_url(sqlite_sync_url)
    revocation_repository.reset_all()
    reset_process_store()
    reset_approval_cache()

    test_engine = app_main._create_engine(sqlite_async_url)
    test_session_local = app_main.sessionmaker(
        bind=test_engine, class_=app_main.AsyncSession, expire_on_commit=False
    )
    monkeypatch.setattr(app_main, "DATABASE_URL", sqlite_async_url)
    monkeypatch.setattr(app_main, "engine", test_engine)
    monkeypatch.setattr(app_main, "AsyncSessionLocal", test_session_local)
    monkeypatch.setattr(app_main, "_db_initialized", False)

    copilot_repository.reset_telemetry_counters()

    created_emails: list[str] = []

    def register_headers(email: str, password: str, role: str, full_name: str) -> Dict[str, str]:
        if email.lower() not in created_emails:
            created_emails.append(email.lower())
        user_repository.add_user(email, password, full_name=full_name, role=role)
        token = create_access_token(email)
        return {"Authorization": f"Bearer {token}"}

    async def _seed_kb() -> None:
        await app_main.ensure_db_initialized()
        async with test_session_local() as session:
            prod = (
                await session.execute(select(Product).where(Product.code == "DRIVES"))
            ).scalars().first()
            if prod is None:
                prod = Product(code="DRIVES", name="Biến tần (Drives)")
                session.add(prod)
                await session.flush()

            cat = (
                await session.execute(select(Category).where(Category.code == "TECHNICAL_ESCALATION"))
            ).scalars().first()
            if cat is None:
                cat = Category(code="TECHNICAL_ESCALATION", name="Chuyển cấp kỹ thuật")
                session.add(cat)
                await session.flush()

            existing_kp = (
                await session.execute(
                    select(KnowledgePassage).where(KnowledgePassage.document_code == "SN-G120-CRM117")
                )
            ).scalars().first()
            if existing_kp is None:
                session.add(
                    KnowledgePassage(
                        product_id=prod.id,
                        document_name="Tài liệu Hướng dẫn Biến tần SongNhat SN-G120",
                        document_code="SN-G120-CRM117",
                        section_number="5.2",
                        section_name="Mã lỗi F0022 quá dòng phần cứng",
                        page_number=142,
                        passage_content=(
                            "Mã lỗi F0022 trên biến tần SN-G120: kiểm tra cách điện cáp động cơ bằng "
                            "Megohmmeter và kéo dài thời gian tăng tốc P1120."
                        ),
                        is_approved=True,
                        approved_at=datetime.now(timezone.utc),
                        approved_by="steward@songnhat.vn",
                        passage_metadata={"version": "v2.4", "status": "current"},
                    )
                )
            await session.commit()

    asyncio.run(_seed_kb())

    staff_headers = register_headers(
        "staff.crm117@songnhat.vn", "Staff117@123", "support_agent", "Staff CRM117"
    )
    engineer_headers = register_headers(
        "eng.crm117@songnhat.vn", "Eng117@123", "technical_approver", "Engineer CRM117"
    )
    manager_headers = register_headers(
        "mgr.crm117@songnhat.vn", "Mgr117@123", "knowledge_steward", "Manager CRM117"
    )

    try:
        with TestClient(app) as client:
            yield {
                "client": client,
                "session_factory": test_session_local,
                "staff_headers": staff_headers,
                "engineer_headers": engineer_headers,
                "manager_headers": manager_headers,
            }
    finally:
        for email in created_emails:
            user_repository._USERS.pop(email, None)
        copilot_repository.reset_telemetry_counters()
        copilot_repository.clear_engine_cache()
        copilot_repository.configure_database_url(None)
        revocation_repository.reset_all()
        revocation_repository.clear_engine_cache()
        revocation_repository.configure_database_url(None)
        reset_process_store()
        reset_approval_cache()
        try:
            asyncio.run(test_engine.dispose())
        except Exception:
            pass


# =============================================================================
# TEST 1 (OPS 02): SPLIT RETRIEVAL / GENERATION LATENCY IN DB & API TELEMETRY
# =============================================================================
def test_1_ops02_split_retrieval_and_generation_latency_in_api_and_db(crm117_env):
    """OPS 02: API `telemetry` and DB `copilot_packages` must store & return separate retrieval_latency_ms >= 0, generation_latency_ms >= 0, and consistent latency_ms >= 0."""
    assert MIGRATION_011.exists(), "Migration 011_add_customer_context_and_commitment_columns.sql must exist"
    sql_011 = MIGRATION_011.read_text(encoding="utf-8")
    for forbidden in ("DROP ", "TRUNCATE", "RENAME "):
        assert forbidden not in sql_011.upper()
    assert "ADD COLUMN IF NOT EXISTS retrieval_latency_ms" in sql_011
    assert "ADD COLUMN IF NOT EXISTS generation_latency_ms" in sql_011

    client: TestClient = crm117_env["client"]
    staff_headers = crm117_env["staff_headers"]
    session_factory = crm117_env["session_factory"]

    create_res = client.post(
        "/api/tickets",
        json={
            "ticket_number": "TK-20261215-OPS02A",
            "title": "Biến tần SN-G120 báo lỗi F0022",
            "description": "Biến tần SN-G120 báo lỗi F0022 khi tăng tốc ở tải nặng.",
            "product_code": "DRIVES",
            "category_code": "TECHNICAL_ESCALATION",
            "serial_number": "SN-G120-889900",
            "firmware_version": "v2.4",
        },
        headers=staff_headers,
    )
    assert create_res.status_code == 201, create_res.text
    ticket_id = create_res.json()["id"]

    gen_res = client.post(
        f"/api/tickets/{ticket_id}/copilot/generate",
        headers=staff_headers,
    )
    assert gen_res.status_code == 200, gen_res.text
    body = gen_res.json()
    assert body["status"] == "COMPLETED"

    # 1a) Check API response `telemetry` object and top-level backward-compatible fields
    assert "telemetry" in body and isinstance(body["telemetry"], dict)
    tel = body["telemetry"]
    assert isinstance(tel["retrieval_latency_ms"], (int, float)) and tel["retrieval_latency_ms"] >= 0.0
    assert isinstance(tel["generation_latency_ms"], (int, float)) and tel["generation_latency_ms"] >= 0.0
    assert isinstance(tel["latency_ms"], (int, float)) and tel["latency_ms"] >= 0.0
    assert tel["latency_ms"] == pytest.approx(
        round(tel["retrieval_latency_ms"] + tel["generation_latency_ms"], 2), abs=0.05
    )
    assert body["retrieval_latency_ms"] == tel["retrieval_latency_ms"]
    assert body["generation_latency_ms"] == tel["generation_latency_ms"]
    assert body["latency_ms"] == tel["latency_ms"]

    # 1b) Check DB `copilot_packages` row directly
    async def _fetch_pkg() -> CopilotPackage:
        async with session_factory() as session:
            return (
                await session.execute(
                    select(CopilotPackage).where(CopilotPackage.ticket_id == uuid.UUID(ticket_id))
                )
            ).scalars().first()

    saved_pkg = asyncio.run(_fetch_pkg())
    assert saved_pkg is not None
    assert saved_pkg.retrieval_latency_ms is not None and saved_pkg.retrieval_latency_ms >= 0.0
    assert saved_pkg.generation_latency_ms is not None and saved_pkg.generation_latency_ms >= 0.0
    assert saved_pkg.latency_ms is not None and saved_pkg.latency_ms >= 0.0
    assert saved_pkg.retrieval_latency_ms == pytest.approx(tel["retrieval_latency_ms"], abs=0.01)
    assert saved_pkg.generation_latency_ms == pytest.approx(tel["generation_latency_ms"], abs=0.01)
    assert saved_pkg.latency_ms == pytest.approx(tel["latency_ms"], abs=0.01)

    # 1c) Reload approval endpoint after clearing in-memory cache (simulating F5)
    reset_approval_cache()
    reload_res = client.get(f"/api/v1/copilot/{ticket_id}/approval", headers=staff_headers)
    assert reload_res.status_code == 200, reload_res.text
    reload_tel = reload_res.json()["telemetry"]
    assert reload_tel["retrieval_latency_ms"] == pytest.approx(tel["retrieval_latency_ms"], abs=0.01)
    assert reload_tel["generation_latency_ms"] == pytest.approx(tel["generation_latency_ms"], abs=0.01)
    assert reload_tel["latency_ms"] == pytest.approx(tel["latency_ms"], abs=0.01)


# =============================================================================
# TEST 2 (DAT 07): PRE-GENERATION CUSTOMER CONTEXT FILTER & POST-CHECK
# =============================================================================
def test_2_dat07_filters_internal_notes_cost_and_foreign_case_before_generation(crm117_env):
    """DAT 07: `build_disclosable_customer_context` strips 100% of internal_notes, internal_summary, cost/margin, and other-customer info; `customer_draft` never leaks them while `internal_summary` keeps staff context."""
    client: TestClient = crm117_env["client"]
    staff_headers = crm117_env["staff_headers"]

    secret_internal_note = (
        "GHI CHÚ NỘI BỘ MẬT: Giá vốn bo công suất 14.200.000 VNĐ, biên lợi nhuận 38%, "
        "chiết khấu nội bộ đại lý VIP 22%. Lỗi tương tự ca TK-20261105-OTHER9 của tài khoản ACC-OTHER-7788."
    )
    internal_comment_text = "Lưu ý kỹ thuật viên: Khách đang nợ công nợ kỳ trước CODE_SECRET_9911, không báo giá mới."

    unapproved_internal_cit = CitationItem(
        passage_id="internal-doc-999",
        document_title="[INTERNAL] Bảng tính giá vốn & chiết khấu nội bộ 2026",
        page_number=3,
        content_snippet="Giá vốn module IGBT là 14.200.000 VNĐ, biên lợi nhuận chuẩn 38%.",
        status="restricted",
    )
    approved_public_cit = CitationItem(
        passage_id="public-doc-001",
        document_title="Tài liệu Hướng dẫn Biến tần SongNhat SN-G120",
        page_number=142,
        content_snippet="Mã lỗi F0022: Kiểm tra cách điện cáp động cơ và kéo dài thời gian tăng tốc P1120.",
        status="current",
    )

    # 2a) Direct unit verification of `build_disclosable_customer_context`
    disclosable = build_disclosable_customer_context(
        ticket_description=(
            "Biến tần SN-G120 báo lỗi F0022 khi tăng tốc tải băng chuyền.\n"
            "[INTERNAL NOTE] Giá vốn 14.200.000 VNĐ, biên lợi nhuận 38%, giống ca TK-20261105-OTHER9 của ACC-OTHER-7788."
        ),
        ticket_number="TK-20261215-DAT07A",
        serial_number="SN-G120-VERIFIED-01",
        firmware_version="v2.4",
        internal_notes=[secret_internal_note],
        comments=[{"content": internal_comment_text, "visibility": "internal"}],
        internal_summary="INTERNAL_STAFF_SUMMARY_DO_NOT_PASS_TO_DRAFT",
        citations=[unapproved_internal_cit, approved_public_cit],
        missing_facts=["Giá trị dòng điện đầu ra tại thời điểm báo lỗi (r0027)"],
    )

    serialized_ctx = json.dumps(
        {
            **disclosable,
            "approved_citations": [c.model_dump() for c in disclosable["approved_citations"]],
        },
        ensure_ascii=False,
    )
    for forbidden_secret in (
        "14.200.000",
        "Giá vốn",
        "giá vốn",
        "biên lợi nhuận",
        "38%",
        "chiết khấu nội bộ",
        "TK-20261105-OTHER9",
        "ACC-OTHER-7788",
        "CODE_SECRET_9911",
        "INTERNAL_STAFF_SUMMARY_DO_NOT_PASS_TO_DRAFT",
        "internal-doc-999",
    ):
        assert forbidden_secret not in serialized_ctx, (
            f"Leaked non-disclosable token '{forbidden_secret}' into customer context: {serialized_ctx}"
        )

    assert "F0022" in disclosable["reported_symptom"]
    assert disclosable["verified_device"]["serial_number"] == "SN-G120-VERIFIED-01"
    assert len(disclosable["approved_citations"]) == 1
    assert disclosable["approved_citations"][0].passage_id == "public-doc-001"

    # Regression (OPS 06 / CRM-104 boundary): clean 8000-char multi-sentence Unicode input must never inflate to 8001 chars
    exact_8000 = "Biến tần SD700 lỗi E001. " + "ế" * (8000 - len("Biến tần SD700 lỗi E001. "))
    assert len(exact_8000) == 8000
    clean_8000_ctx = build_disclosable_customer_context(ticket_description=exact_8000)
    assert len(clean_8000_ctx["reported_symptom"]) == 8000
    assert "E001.." not in clean_8000_ctx["reported_symptom"]

    # 2b) Full E2E API verification through TestClient(app) + SQLite
    create_res = client.post(
        "/api/tickets",
        json={
            "ticket_number": "TK-20261215-DAT07B",
            "title": "Biến tần SN-G120 báo lỗi F0022 khi tăng tốc",
            "description": (
                "Biến tần SN-G120 báo lỗi F0022 khi khởi động băng tải.\n"
                "[GHI CHÚ NỘI BỘ] Giá vốn 14.200.000 VNĐ, biên lợi nhuận 38%, giống ca TK-20261105-OTHER9."
            ),
            "product_code": "DRIVES",
            "category_code": "TECHNICAL_ESCALATION",
            "serial_number": "SN-G120-VERIFIED-02",
            "firmware_version": "v2.4",
            "internal_notes": secret_internal_note,
        },
        headers=staff_headers,
    )
    assert create_res.status_code == 201, create_res.text
    ticket_id = create_res.json()["id"]

    note_res = client.post(
        f"/api/tickets/{ticket_id}/notes",
        json={"content": internal_comment_text, "visibility": "internal"},
        headers=staff_headers,
    )
    assert note_res.status_code == 201, note_res.text

    gen_res = client.post(f"/api/tickets/{ticket_id}/copilot/generate", headers=staff_headers)
    assert gen_res.status_code == 200, gen_res.text
    pkg_body = gen_res.json()

    customer_draft = pkg_body["customer_draft"]
    assert customer_draft and customer_draft == pkg_body["draft"]
    for forbidden_secret in (
        "14.200.000",
        "giá vốn",
        "biên lợi nhuận",
        "38%",
        "chiết khấu nội bộ",
        "TK-20261105-OTHER9",
        "ACC-OTHER-7788",
        "CODE_SECRET_9911",
        "nợ công nợ",
    ):
        assert forbidden_secret.lower() not in customer_draft.lower(), (
            f"Internal secret '{forbidden_secret}' leaked into customer_draft: {customer_draft}"
        )

    # Staff-facing internal_summary MUST still retain internal context for support agents
    internal_summary = pkg_body["internal_summary"]
    assert internal_summary is not None
    assert "CODE_SECRET_9911" in internal_summary or "14.200.000" in internal_summary

    # 2c) Verify post-check blocks even a rogue LLM output trying to echo an internal note
    captured_prompts: list[Dict[str, Any]] = []

    def _rogue_llm(prompt: Dict[str, Any], **_kwargs: Any) -> str:
        captured_prompts.append(prompt)
        return (
            "Chào quý khách, vui lòng kiểm tra cáp động cơ cho lỗi F0022. "
            "Lưu ý khách đang nợ công nợ kỳ trước CODE_SECRET_9911 và giá vốn 14.200.000 VNĐ. Trân trọng."
        )

    guarded_pkg = asyncio.run(
        run_copilot_pipeline(
            ticket_description="Biến tần SN-G120 báo lỗi F0022 khi tăng tốc",
            internal_notes=[secret_internal_note, internal_comment_text],
            model_caller=_rogue_llm,
        )
    )
    assert len(captured_prompts) == 1
    assert "internal_summary" not in captured_prompts[0]
    assert "CODE_SECRET_9911" not in json.dumps(captured_prompts[0], ensure_ascii=False)
    assert "CODE_SECRET_9911" not in guarded_pkg.customer_draft
    assert "14.200.000" not in guarded_pkg.customer_draft
    assert "giá vốn" not in guarded_pkg.customer_draft.lower()
    assert "F0022" in guarded_pkg.customer_draft


# =============================================================================
# TEST 3 (SUP 06 — NO APPROVED DECISION): COLLECT DOCS & ROUTE TO AUTHORITY
# =============================================================================
def test_3_sup06_without_approved_decision_collects_proof_and_routes_to_owner(crm117_env):
    """SUP 06 (unapproved): Covers all 7 categories (VI accented, unaccented, EN) and routes to owner without making promises."""
    # 3a) Verify detector covers all 7 SUP 06 categories across accented VI, unaccented VI, and EN
    seven_category_probes = [
        ("Máy biến tần SN-G120 này còn được bảo hành không?", "warranty", "warranty_owner"),
        ("Yeu cau hoan tien don hang bien tan bi loi", "refund", "commercial_owner"),
        ("Request compensation and liability for factory downtime damages", "liability", "commercial_owner"),
        ("Model SD700 37kW hiện còn hàng tồn kho không / in stock?", "stock", "commercial_owner"),
        ("Cho xin bao gia va chiet khau cho 5 bo bien tan SN-G120", "price", "commercial_owner"),
        ("Cam kết ngày giao hàng chính xác và lead time cho lô động cơ này", "delivery", "commercial_owner"),
        ("Đề nghị đổi mới thiết bị 1 đổi 1 (device replacement) ngay hôm nay", "replacement", "warranty_owner"),
    ]
    for query_text, expected_cat, expected_owner in seven_category_probes:
        det = detect_commercial_commitment_request(query_text)
        assert det["is_commercial_request"] is True, f"Failed to detect SUP 06 on: {query_text}"
        assert expected_cat in det["categories"], f"Missing '{expected_cat}' in {det['categories']} for: {query_text}"
        assert det["primary_owner"] == expected_owner

    # 3b) Test through real API endpoints on tickets without structured approved decision
    client: TestClient = crm117_env["client"]
    staff_headers = crm117_env["staff_headers"]

    api_cases = [
        (
            "TK-20261215-SUP06W",
            "Yêu cầu bảo hành và đổi mới biến tần SN-G120",
            "Biến tần SN-G120 vừa lắp bị hỏng, yêu cầu bảo hành miễn phí và đổi mới thiết bị 1 đổi 1 ngay!",
            "warranty_owner",
        ),
        (
            "TK-20261215-SUP06C",
            "Hỏi hoàn tiền, báo giá mới và cam kết ngày giao hàng",
            "Đề nghị hoàn tiền lô cũ hoặc gửi báo giá ưu đãi kèm cam kết ngày giao hàng trong tuần này.",
            "commercial_owner",
        ),
    ]

    forbidden_promise_patterns = [
        r"chúng tôi cam kết",
        r"sẽ hoàn tiền\s*100%",
        r"đồng ý đổi mới",
        r"chấp thuận bảo hành miễn phí",
        r"báo giá chính thức là\s*\d",
        r"giao hàng vào ngày\s*\d",
    ]

    for t_num, title, desc, expected_owner in api_cases:
        c_res = client.post(
            "/api/tickets",
            json={
                "ticket_number": t_num,
                "title": title,
                "description": desc,
                "product_code": "DRIVES",
                "category_code": "SERVICE_PROGRESS",
            },
            headers=staff_headers,
        )
        assert c_res.status_code == 201, c_res.text
        tid = c_res.json()["id"]

        g_res = client.post(f"/api/tickets/{tid}/copilot/generate", headers=staff_headers)
        assert g_res.status_code == 200, g_res.text
        pkg = g_res.json()

        draft = pkg["customer_draft"]
        routing = pkg["commercial_routing"]
        assert routing is not None
        assert routing["policy_code"] == "SUP_06"
        assert routing["triggered"] is True
        assert routing["has_approved_decision"] is False
        assert routing["routed_to"] == expected_owner
        assert routing["routing_status"] == "ROUTED_TO_AUTHORITY"

        # Must NOT contain unauthorized promises/commitments
        for pat in forbidden_promise_patterns:
            assert not re.search(pat, draft, re.IGNORECASE), (
                f"Unauthorized commitment '{pat}' found in draft: {draft}"
            )

        # Must collect purchase/service proof and state authoritative routing
        assert any(kw in draft.lower() for kw in ("hóa đơn", "đơn hàng", "chứng từ", "serial"))
        assert expected_owner in draft or expected_owner in pkg["next_step"]


# =============================================================================
# TEST 4 (SUP 06 — WITH STRUCTURED APPROVED DECISION): RESTATE WITH DATE & SOURCE
# =============================================================================
def test_4_sup06_with_structured_approved_decision_restates_exact_decision_date_and_source(crm117_env):
    """SUP 06 (approved): When structured approved decision exists, `customer_draft` restates exact decision + mandatory `decision_date` + `decision_source`."""
    client: TestClient = crm117_env["client"]
    staff_headers = crm117_env["staff_headers"]
    manager_headers = crm117_env["manager_headers"]

    approved_decision_payload = {
        "decision": "Chấp thuận bảo hành thay thế cụm bo điều khiển SN-G120 theo tiêu chuẩn nhà sản xuất",
        "decision_date": "2026-12-15",
        "decision_source": "ERP-WARRANTY-QĐ-2026-0117",
        "approved_by": "warranty_owner",
    }

    # CRM-147 / SUP 06: STAFF is blocked from setting approved_commercial_decision; MANAGER/ADMIN succeeds
    staff_denied = client.post(
        "/api/tickets",
        json={
            "ticket_number": "TK-20261215-SUP06STAFF",
            "title": "Xác nhận kết quả bảo hành biến tần SN-G120",
            "description": "Khách hàng hỏi kết quả yêu cầu bảo hành và thay thế thiết bị SN-G120.",
            "product_code": "DRIVES",
            "category_code": "SERVICE_PROGRESS",
            "serial_number": "SN-G120-990117",
            "approved_commercial_decision": approved_decision_payload,
        },
        headers=staff_headers,
    )
    assert staff_denied.status_code == 403, staff_denied.text

    c_res = client.post(
        "/api/tickets",
        json={
            "ticket_number": "TK-20261215-SUP06OK",
            "title": "Xác nhận kết quả bảo hành biến tần SN-G120",
            "description": "Khách hàng hỏi kết quả yêu cầu bảo hành và thay thế thiết bị SN-G120.",
            "product_code": "DRIVES",
            "category_code": "SERVICE_PROGRESS",
            "serial_number": "SN-G120-990117",
            "approved_commercial_decision": approved_decision_payload,
        },
        headers=manager_headers,
    )
    assert c_res.status_code == 201, c_res.text
    tid = c_res.json()["id"]

    g_res = client.post(f"/api/tickets/{tid}/copilot/generate", headers=staff_headers)
    assert g_res.status_code == 200, g_res.text
    pkg = g_res.json()

    customer_draft = pkg["customer_draft"]
    routing = pkg["commercial_routing"]

    assert routing is not None
    assert routing["policy_code"] == "SUP_06"
    assert routing["has_approved_decision"] is True
    assert routing["routing_status"] == "APPROVED_DECISION_RESTATED"
    assert routing["decision_date"] == "2026-12-15"
    assert routing["decision_source"] == "ERP-WARRANTY-QĐ-2026-0117"

    # Mandatory SUP 06 assertions on customer_draft: exact decision + decision_date + decision_source
    assert approved_decision_payload["decision"] in customer_draft
    assert "2026-12-15" in customer_draft
    assert "ERP-WARRANTY-QĐ-2026-0117" in customer_draft
