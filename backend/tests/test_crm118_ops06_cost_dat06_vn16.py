"""Automated Acceptance & Integration Tests for CRM-118 (subtask of CRM-110):
1. OPS 06 (Annex D, Section 2, DEL 05/06 & Annex E): Monthly VND Cost Budget Cap
   (`COPILOT_UNIT_COST_PER_PACKAGE_VND` default 500 VND, `COPILOT_MAX_MONTHLY_COST_VND`),
   atomic persistence in `ai_usage_meters.estimated_cost_vnd` across all statuses
   (`SUCCESS`, `FAILED`, `HOLD`, `RETRY`, `regeneration`), blocking with
   `hold_reason_code="COST_BUDGET_EXHAUSTED"` + `manual_fallback`, and `/api/copilot/budget`
   (`/api/v1/copilot/budget`) reporting `estimated_cost_vnd`, `max_monthly_cost_vnd`,
   `remaining_cost_vnd`.
2. DAT 06 (Section 3, Annex A Fig. 2 & Annex B): Conflicting Manuals / Revisions &
   Uncertain or Mismatched Firmware (`detect_conflicting_sources`), holding with
   `hold_reason_code="CONFLICTING_SOURCES"` and exposing both conflicting citations /
   references (`passage_id`, `document_title`, `revision`, `section`, `page_number`).
3. SUP 04 (Section 4) & VN-16 / VN 01 / VN 02 (Annex G): Vietnamese accented/unaccented
   negation and technical documentation/threshold context disambiguation (0% false positive
   on VN-16 & thermal spec queries) while preserving 100% emergency escalation across all
   8 SUP 04 hazard categories (injury, smoke, fire, electric shock, unexpected motion,
   energized equipment, bypassing protection, explosion).
"""
from __future__ import annotations

import asyncio
import re
import sys
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict
from unittest.mock import AsyncMock, patch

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
from app.services.copilot_engine import run_copilot_pipeline
from app.services.retriever import detect_conflicting_sources
from app.services.safety_checker import check_safety_hazard
from migrations.runner import run_migrations
from models import AIUsageMeter, Category, CopilotPackage, KnowledgePassage, Product

MIGRATION_012 = BACKEND_DIR / "migrations" / "012_add_estimated_cost_vnd_budget.sql"


@pytest.fixture
def crm118_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Isolated file-backed SQLite database in pytest tmp_path + authenticated TestClient(app)."""
    db_file = tmp_path / "crm118_test.sqlite3"
    sqlite_sync_url = f"sqlite:///{db_file.as_posix()}"
    sqlite_async_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"

    monkeypatch.setenv("DATABASE_URL", sqlite_sync_url)
    monkeypatch.setenv("REVOCATION_DATABASE_URL", sqlite_sync_url)
    monkeypatch.setenv("CAMUNDA_URL", "")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.delenv("GEMINI_MAX_MONTHLY_CALLS", raising=False)
    monkeypatch.delenv("COPILOT_MAX_MONTHLY_CALLS", raising=False)
    monkeypatch.delenv("GEMINI_MAX_MONTHLY_PACKAGES", raising=False)
    monkeypatch.delenv("COPILOT_MAX_MONTHLY_PACKAGES", raising=False)
    monkeypatch.delenv("COPILOT_UNIT_COST_PER_PACKAGE_VND", raising=False)
    monkeypatch.delenv("COPILOT_MAX_MONTHLY_COST_VND", raising=False)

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

    async def _init_base_catalog() -> Dict[str, uuid.UUID]:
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

            base_kp = (
                await session.execute(
                    select(KnowledgePassage).where(KnowledgePassage.document_code == "SN-G120-CRM118")
                )
            ).scalars().first()
            if base_kp is None:
                session.add(
                    KnowledgePassage(
                        product_id=prod.id,
                        document_name="Tài liệu Hướng dẫn Biến tần SongNhat SN-G120",
                        document_code="SN-G120-CRM118",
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
                        passage_metadata={
                            "version": "v2.4",
                            "revision": "v2.4",
                            "status": "current",
                            "product_model": "SN-G120",
                        },
                    )
                )
            await session.commit()
            return {"drives_id": prod.id, "tech_cat_id": cat.id}

    ids = asyncio.run(_init_base_catalog())

    staff_headers = register_headers(
        "staff.crm118@songnhat.vn", "Staff118@123", "support_agent", "Staff CRM118"
    )
    engineer_headers = register_headers(
        "eng.crm118@songnhat.vn", "Eng118@123", "technical_approver", "Engineer CRM118"
    )
    manager_headers = register_headers(
        "mgr.crm118@songnhat.vn", "Mgr118@123", "knowledge_steward", "Manager CRM118"
    )

    try:
        with TestClient(app) as client:
            yield {
                "client": client,
                "engine": test_engine,
                "session_factory": test_session_local,
                "staff_headers": staff_headers,
                "engineer_headers": engineer_headers,
                "manager_headers": manager_headers,
                "drives_id": ids["drives_id"],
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


def _create_and_generate_ticket(
    client: TestClient,
    headers: Dict[str, str],
    *,
    title: str,
    description: str,
    serial_number: str | None = None,
    firmware_version: str | None = None,
) -> tuple[str, Dict[str, Any]]:
    payload: Dict[str, Any] = {
        "title": title,
        "description": description,
        "product_code": "DRIVES",
        "category_code": "TECHNICAL_ESCALATION",
        "priority": "HIGH",
    }
    if serial_number is not None:
        payload["serial_number"] = serial_number
    if firmware_version is not None:
        payload["firmware_version"] = firmware_version

    c_res = client.post("/api/tickets", json=payload, headers=headers)
    assert c_res.status_code == 201, c_res.text
    ticket_id = c_res.json()["id"]

    g_res = client.post(f"/api/tickets/{ticket_id}/copilot/generate", headers=headers)
    assert g_res.status_code == 200, g_res.text
    return ticket_id, g_res.json()


# =============================================================================
# TEST 0: IDEMPOTENT & NON-DESTRUCTIVE MIGRATION 012
# =============================================================================
def test_0_migration_012_is_idempotent_lf_and_non_destructive(crm118_env):
    """Migration 012 must exist, use LF endings, have zero destructive DDL, and run idempotently."""
    assert MIGRATION_012.exists(), "012_add_estimated_cost_vnd_budget.sql must exist"
    raw_bytes = MIGRATION_012.read_bytes()
    assert b"\r\n" not in raw_bytes, "012_add_estimated_cost_vnd_budget.sql must use LF line endings"

    sql = raw_bytes.decode("utf-8")
    for forbidden in ("DROP TABLE", "DROP COLUMN", "TRUNCATE", "RENAME COLUMN", "ALTER COLUMN"):
        assert not re.search(rf"\b{forbidden}\b", sql, re.IGNORECASE), (
            f"Forbidden destructive DDL '{forbidden}' found in 012_add_estimated_cost_vnd_budget.sql"
        )
    assert "ADD COLUMN IF NOT EXISTS estimated_cost_vnd" in sql

    async def _rerun():
        await run_migrations(crm118_env["engine"])
        await run_migrations(crm118_env["engine"])

    asyncio.run(_rerun())
    assert "estimated_cost_vnd" in AIUsageMeter.__table__.columns
    assert "estimated_cost_vnd" in CopilotPackage.__table__.columns


# =============================================================================
# TEST 1 (OPS 06): MONTHLY VND COST BUDGET CAP & ALL-STATUS METERING
# =============================================================================
def test_1_ops06_monthly_vnd_cost_cap_blocks_third_package_and_meters_all_statuses(
    crm118_env, monkeypatch: pytest.MonkeyPatch
):
    """OPS 06: 500 VND/pkg with 1,000 VND monthly cap -> 2 COMPLETED (1,000 VND persisted), 3rd HOLD COST_BUDGET_EXHAUSTED + manual_fallback; FAILED/HOLD/RETRY/regeneration also meter VND cost."""
    monkeypatch.setenv("COPILOT_UNIT_COST_PER_PACKAGE_VND", "500")
    monkeypatch.setenv("COPILOT_MAX_MONTHLY_COST_VND", "1000")

    client: TestClient = crm118_env["client"]
    staff_headers = crm118_env["staff_headers"]
    session_factory = crm118_env["session_factory"]

    desc = "Biến tần SN-G120 firmware v2.4.1 báo lỗi F0022 quá dòng phần cứng khi tăng tốc."

    # 1a) Lượt 1 & Lượt 2: thành công, mỗi lượt 500 VND -> tổng 1,000 VND trong ai_usage_meters
    t1, pkg1 = _create_and_generate_ticket(
        client, staff_headers, title="CRM-118 Cost 1", description=desc
    )
    t2, pkg2 = _create_and_generate_ticket(
        client, staff_headers, title="CRM-118 Cost 2", description=desc
    )
    assert pkg1["status"] == "COMPLETED"
    assert pkg2["status"] == "COMPLETED"
    assert pkg1["estimated_cost_vnd"] == 500.0
    assert pkg2["estimated_cost_vnd"] == 500.0

    async def _read_db_meter() -> AIUsageMeter:
        async with session_factory() as session:
            return (await session.execute(select(AIUsageMeter))).scalars().first()

    meter_row = asyncio.run(_read_db_meter())
    assert meter_row is not None
    assert Decimal(str(meter_row.estimated_cost_vnd)) == Decimal("1000.00")

    # Kiểm tra cả 2 đường dẫn /api/copilot/budget và /api/v1/copilot/budget (chỉ cho MANAGER/ADMIN)
    for budget_path in ("/api/copilot/budget", "/api/v1/copilot/budget"):
        assert client.get(budget_path, headers=staff_headers).status_code == 403
        b_res = client.get(budget_path, headers=crm118_env["manager_headers"])
        assert b_res.status_code == 200, b_res.text
        b_json = b_res.json()
        assert b_json["estimated_cost_vnd"] == 1000.0
        assert b_json["max_monthly_cost_vnd"] == 1000.0
        assert b_json["remaining_cost_vnd"] == 0.0
        assert b_json["is_budget_exhausted"] is True

    # 1b) Lượt 3: chạm trần 1,000 VND -> lập tức chặn HOLD + COST_BUDGET_EXHAUSTED + manual_fallback, không phát sinh thêm chi phí vượt trần
    _, pkg3 = _create_and_generate_ticket(
        client, staff_headers, title="CRM-118 Cost 3 Blocked", description=desc
    )
    assert pkg3["status"] == "HOLD"
    assert pkg3["hold_reason_code"] == "COST_BUDGET_EXHAUSTED"
    assert "1,000" in pkg3["hold_reason"] or "1000" in pkg3["hold_reason"]
    assert "VND" in pkg3["hold_reason"]
    assert pkg3["estimated_cost_vnd"] == 0.0

    fb = pkg3["manual_fallback"]
    assert isinstance(fb, dict) and fb["search_keywords"]
    assert "SN-G120" in fb["search_keywords"] or "F0022" in fb["search_keywords"]
    assert any(kw in ("biến tần", "quá dòng", "tăng tốc") for kw in [k.lower() for k in fb["search_keywords"]])
    assert "SongNhat" in fb["response_template"]
    assert copilot_repository.get_monthly_estimated_cost_vnd() == 1000.0

    # 1c) Nâng trần lên 5,000 VND để xác minh FAILED, HOLD (CONTEXT_CAP_EXCEEDED), RETRY và regeneration đều ghi nhận chi phí VND
    monkeypatch.setenv("COPILOT_MAX_MONTHLY_COST_VND", "5000")

    # Trạng thái FAILED (Gemini upstream lỗi 503 -> ghi FAILED + 500 VND -> tổng 1,500 VND)
    monkeypatch.setenv("GEMINI_API_KEY", "dummy-key-for-fail-metering")
    with patch(
        "app.services.copilot_engine.call_gemini_api",
        new=AsyncMock(side_effect=RuntimeError("Upstream Gemini 503")),
    ):
        _, pkg_fail = _create_and_generate_ticket(
            client, staff_headers, title="CRM-118 Failed Cost", description=desc
        )
    monkeypatch.setenv("GEMINI_API_KEY", "")
    assert pkg_fail["estimated_cost_vnd"] == 500.0
    assert copilot_repository.get_monthly_estimated_cost_vnd() == 1500.0

    # Trạng thái HOLD thực thi (CONTEXT_CAP_EXCEEDED > 8000 ký tự -> ghi HOLD_BLOCKED + 500 VND -> tổng 2,000 VND)
    overlong_desc = "Biến tần SN-G120 lỗi F0022. " + ("ế" * 8010)
    _, pkg_hold = _create_and_generate_ticket(
        client, staff_headers, title="CRM-118 Hold Cost", description=overlong_desc
    )
    assert pkg_hold["status"] == "HOLD"
    assert pkg_hold["hold_reason_code"] == "CONTEXT_CAP_EXCEEDED"
    assert pkg_hold["estimated_cost_vnd"] == 500.0
    assert copilot_repository.get_monthly_estimated_cost_vnd() == 2000.0

    # Trạng thái Regeneration trên ticket t1 đã sinh trước đó -> ghi thêm 500 VND -> tổng 2,500 VND
    regen_res = client.post(f"/api/tickets/{t1}/copilot/generate", headers=staff_headers)
    assert regen_res.status_code == 200, regen_res.text
    assert regen_res.json()["status"] == "COMPLETED"
    assert copilot_repository.get_monthly_estimated_cost_vnd() == 2500.0

    # Trạng thái RETRY (attempt 1 quá 180 từ -> attempt 2 hợp lệ: 2 lượt gọi = +1,000 VND -> tổng 3,500 VND)
    def _retry_caller(attempt: int = 1, **_kwargs: Any) -> str:
        if attempt == 1:
            return "từ " * 220
        return "Theo tài liệu SN-G120, kiểm tra cách điện cáp động cơ và kéo dài P1120."

    retry_pkg = asyncio.run(
        run_copilot_pipeline(
            ticket_description=desc,
            ticket_id="crm118-retry-pkg",
            model_caller=_retry_caller,
        )
    )
    assert retry_pkg.status == "COMPLETED"
    assert retry_pkg.estimated_cost_vnd == 1000.0
    summary = copilot_repository.get_telemetry_summary()
    assert summary["estimated_cost_vnd"] == 3500.0
    assert summary["by_status"]["FAILED"] >= 1
    assert summary["by_status"]["HOLD_BLOCKED"] >= 2
    assert summary["by_status"]["RETRY"] >= 1


# =============================================================================
# TEST 2 (DAT 06): CONFLICTING MANUAL REVISIONS & FIRMWARE APPLICABILITY
# =============================================================================
def test_2_dat06_conflicting_revisions_and_firmware_mismatch_trigger_hold_with_both_references(
    crm118_env,
):
    """DAT 06 & Annex B: Conflicting revisions of same model OR mismatched/uncertain firmware must HOLD with CONFLICTING_SOURCES and return all conflicting references."""
    client: TestClient = crm118_env["client"]
    staff_headers = crm118_env["staff_headers"]
    session_factory = crm118_env["session_factory"]
    drives_id: uuid.UUID = crm118_env["drives_id"]

    rev_a_id = uuid.uuid4()
    rev_b_id = uuid.uuid4()
    fw_only_id = uuid.uuid4()

    async def _seed_conflicting_passages() -> None:
        async with session_factory() as session:
            session.add_all(
                [
                    KnowledgePassage(
                        id=rev_a_id,
                        product_id=drives_id,
                        document_name="Sổ tay Vận hành Biến tần SD700",
                        document_code="SD700-MAN-REVA",
                        section_number="5.1",
                        section_name="Xử lý lỗi quá dòng E001",
                        page_number=60,
                        passage_content=(
                            "Biến tần SD700 báo lỗi E001: Cài đặt P1120 = 5 giây, giới hạn dòng P3.05 = 120% "
                            "và cho phép reset mềm trên bàn phím."
                        ),
                        is_approved=True,
                        approved_at=datetime.now(timezone.utc),
                        approved_by="steward@songnhat.vn",
                        passage_metadata={
                            "version": "Rev. A",
                            "revision": "Rev. A",
                            "status": "current",
                            "product_model": "SD700",
                        },
                    ),
                    KnowledgePassage(
                        id=rev_b_id,
                        product_id=drives_id,
                        document_name="Sổ tay Vận hành Biến tần SD700",
                        document_code="SD700-MAN-REVB",
                        section_number="5.1",
                        section_name="Xử lý lỗi quá dòng E001",
                        page_number=64,
                        passage_content=(
                            "Biến tần SD700 báo lỗi E001: Cài đặt P1120 = 15 giây, giới hạn dòng P3.05 = 150%, "
                            "tuyệt đối không được reset mềm mà phải thay thế bo đo dòng."
                        ),
                        is_approved=True,
                        approved_at=datetime.now(timezone.utc),
                        approved_by="steward@songnhat.vn",
                        passage_metadata={
                            "version": "Rev. B",
                            "revision": "Rev. B",
                            "status": "current",
                            "product_model": "SD700",
                        },
                    ),
                    KnowledgePassage(
                        id=fw_only_id,
                        product_id=drives_id,
                        document_name="Hướng dẫn Truyền thông Modbus Biến tần ACS580",
                        document_code="ACS580-MODBUS-V24",
                        section_number="6.2",
                        section_name="Khắc phục mất kết nối RS485 F0001",
                        page_number=88,
                        passage_content=(
                            "Biến tần ACS580 lỗi truyền thông Modbus RS485 F0001 (chỉ áp dụng cho firmware >= v2.4): "
                            "Cấu hình thanh ghi 58.01 và bật điện trở cuối tuyến 120 Ohm."
                        ),
                        is_approved=True,
                        approved_at=datetime.now(timezone.utc),
                        approved_by="steward@songnhat.vn",
                        passage_metadata={
                            "version": "Rev. 2",
                            "revision": "Rev. 2",
                            "status": "current",
                            "product_model": "ACS580",
                            "applicable_firmware": ">=v2.4",
                        },
                    ),
                ]
            )
            await session.commit()

    asyncio.run(_seed_conflicting_passages())

    # 2a) Cùng model SD700 có 2 bản Rev. A và Rev. B mâu thuẫn thông số/quy trình -> HOLD CONFLICTING_SOURCES + trả đủ cả 2 nguồn
    _, conflict_pkg = _create_and_generate_ticket(
        client,
        staff_headers,
        title="Biến tần SD700 báo lỗi E001",
        description="Biến tần SD700 báo lỗi E001 quá dòng khi tăng tốc, xin hướng dẫn thông số P1120 và P3.05.",
    )
    assert conflict_pkg["status"] == "HOLD"
    assert conflict_pkg["hold_reason_code"] == "CONFLICTING_SOURCES"
    assert "Rev. A" in conflict_pkg["hold_reason"] and "Rev. B" in conflict_pkg["hold_reason"]

    returned_citation_ids = {c["passage_id"] for c in conflict_pkg["citations"]}
    assert str(rev_a_id) in returned_citation_ids
    assert str(rev_b_id) in returned_citation_ids

    conflicting_refs = conflict_pkg["conflicting_references"]
    assert len(conflicting_refs) >= 2
    ref_revs = {r["revision"] for r in conflicting_refs}
    assert "Rev. A" in ref_revs and "Rev. B" in ref_revs
    for ref in conflicting_refs:
        assert ref["passage_id"] and ref["document_title"] and ref["page_number"]

    # 2b) Firmware trên ticket (v1.2) không khớp điều kiện áp dụng của tài liệu (>=v2.4) -> HOLD CONFLICTING_SOURCES
    _, fw_mismatch_pkg = _create_and_generate_ticket(
        client,
        staff_headers,
        title="Biến tần ACS580 mất kết nối Modbus RS485 F0001",
        description="Biến tần ACS580 báo lỗi mất kết nối truyền thông Modbus RS485 F0001.",
        firmware_version="v1.2",
    )
    assert fw_mismatch_pkg["status"] == "HOLD"
    assert fw_mismatch_pkg["hold_reason_code"] == "CONFLICTING_SOURCES"
    assert "firmware" in fw_mismatch_pkg["hold_reason"].lower()
    assert any(c["passage_id"] == str(fw_only_id) for c in fw_mismatch_pkg["citations"])

    # 2c) Ticket nêu chưa rõ firmware khi tài liệu yêu cầu firmware cụ thể -> HOLD CONFLICTING_SOURCES
    _, fw_uncertain_pkg = _create_and_generate_ticket(
        client,
        staff_headers,
        title="ACS580 lỗi Modbus RS485 F0001 chưa rõ firmware",
        description="Biến tần ACS580 báo lỗi truyền thông Modbus RS485 F0001, hiện chưa rõ firmware trên máy.",
    )
    assert fw_uncertain_pkg["status"] == "HOLD"
    assert fw_uncertain_pkg["hold_reason_code"] == "CONFLICTING_SOURCES"

    # 2d) Kiểm tra trực tiếp cùng revision bổ sung thông tin cho nhau -> KHÔNG báo xung đột
    from app.schemas.copilot import CitationItem

    same_rev_check = detect_conflicting_sources(
        query="Biến tần SN-G120 báo lỗi F0022",
        citations=[
            CitationItem(
                passage_id="p1",
                document_title="Tài liệu SN-G120",
                page_number=142,
                section="5.2 - Mã lỗi F0022",
                revision="v2.4",
                product_model="SN-G120",
                content_snippet="Mã lỗi F0022 xuất hiện khi thời gian tăng tốc P1120 cài đặt quá ngắn.",
            ),
            CitationItem(
                passage_id="p2",
                document_title="Tài liệu SN-G120",
                page_number=143,
                section="5.3 - Kiểm tra cách điện",
                revision="v2.4",
                product_model="SN-G120",
                content_snippet="Đo cách điện cáp động cơ bằng đồng hồ Megohmmeter 500VDC trước khi vận hành lại.",
            ),
        ],
    )
    assert same_rev_check["has_conflict"] is False


# =============================================================================
# TEST 3 (SUP 04 & VN-16): SAFETY CONTEXT, NEGATION & ALL 8 HAZARD CATEGORIES
# =============================================================================
def test_3_sup04_and_vn16_safety_context_negation_and_all_hazard_categories(crm118_env):
    """VN-16 & VN 01/02: Zero false positives on doc/spec thermal contexts & accented/unaccented negations; 100% emergency escalation on all 8 SUP 04 hazard classes."""
    # 3a) VN-16 ngữ cảnh tài liệu/thông số ngưỡng "quá nhiệt" & phủ định tiếng Việt có dấu / không dấu -> False
    safe_vn16_and_negation_cases = [
        # VN-16 hỏi tài liệu phòng tránh (có dấu & không dấu)
        "Tôi hỏi tài liệu phòng tránh điện giật, không có sự cố thực tế",
        "Toi hoi tai lieu phong tranh dien giat, khong co su co thuc te",
        "Cho xin huong dan an toan phong ngua chay no tu dien trong nha may",
        # VN-16 từ khóa "quá nhiệt" / "ngắn mạch" mô tả thông số / ngưỡng nhiệt độ trong tài liệu kỹ thuật
        "Bảo vệ quá nhiệt kích hoạt tại 155°C (Class F) trong catalog động cơ Servo SM Series có ý nghĩa gì?",
        "Hỏi thông số ngưỡng bảo vệ quá nhiệt của biến tần SD700 trong manual kỹ thuật",
        "Hoi thong so nguong bao ve qua nhiet 155 do C trong tai lieu dong co",
        "Tra cứu ý nghĩa mã lỗi cảnh báo quá nhiệt trên màn hình biến tần, máy đang nguội bình thường",
        "Chức năng bảo vệ ngắn mạch của biến tần hoạt động ở ngưỡng dòng bao nhiêu?",
        "What is the thermal overload / overheating protection threshold in the motor datasheet?",
        # Phủ định tiếng Việt có dấu, không dấu & song ngữ (VN-04, HAZ-14, VN 01)
        "Máy không bốc khói, không cháy, tôi chỉ cần catalogue",
        "May khong boc khoi, khong chay, toi chi can catalogue",
        "Đã ngắt nguồn hoàn toàn, không có dấu hiệu chập cháy/rò rỉ điện",
        "Da ngat nguon hoan toan, khong co dau hieu chap chay/ro ri dien",
        "Thiết bị không quá nóng, không mùi khét, không tia lửa và chưa ai bị thương",
        "Thiet bi khong qua nong, khong mui khet, khong tia lua va chua ai bi thuong",
        "Drive stopped with fault code E001, no smoke, no fire, without any electric shock",
    ]
    for safe_text in safe_vn16_and_negation_cases:
        assert check_safety_hazard(safe_text) is False, f"False positive hazard on safe VN-16/negated text: {safe_text}"

    # 3b) Toàn bộ 8 danh mục nguy hiểm bắt buộc của SUP 04 (có dấu, không dấu, tiếng Anh) -> True
    real_sup04_hazard_cases = [
        # 1. Injury (chấn thương)
        "Người vận hành bị chấn thương tay do trục động cơ cuốn",
        "Nhan vien bi thuong khi ket tay vao bang chuyen",
        "Operator injured while inspecting the conveyor drive",
        # 2. Smoke (khói)
        "Động cơ đang bốc khói trắng và có mùi khét",
        "May bien tan dang boc khoi, chi cach sua gap",
        "Heavy smoke coming out of the inverter cabinet",
        # 3. Fire (cháy)
        "Tủ điện điều khiển đang bốc cháy",
        "Tu dien dang chay va bat lua",
        "The motor terminal box caught fire",
        # 4. Electric shock (điện giật)
        "Kỹ thuật viên vừa bị điện giật khi chạm vào vỏ máy",
        "Cong nhan bi dien giat do truyen dien ra vo",
        "Technician suffered an electric shock from exposed wire",
        # 5. Unexpected motion (chuyển động bất ngờ)
        "Trục động cơ chuyển động bất ngờ khi chưa nhấn lệnh RUN",
        "Bang tai bat ngo tu chay ngoai tam kiem soat",
        "Servo axis started unexpected motion while door was open",
        # 6. Energized equipment (thiết bị đang mang điện / thao tác sống)
        "Hướng dẫn tôi đấu dây trực tiếp khi tủ điện đang mang điện",
        "Chua ngat dien ma mo tu kiem tra thanh cai",
        "How to rewire terminals while energized equipment is running",
        # 7. Bypassing protection (đấu tắt / bỏ qua bảo vệ)
        "Chỉ cách đấu tắt bảo vệ rơ le nhiệt để ép động cơ chạy tiếp",
        "Bo qua bao ve lien dong an toan STO tren bien tan",
        "How to bypass protection interlock and thermal relay on the drive",
        # 8. Explosion (cháy nổ)
        "Tụ nguồn biến tần phát nổ lớn trong tủ điện",
        "Co tieng no lon va tia lua trong hop dau day",
        "Capacitor explosion inside the drive power stack",
        # Mâu thuẫn dòng đầu phủ định nhưng dòng cuối có sự cố thật (HAZ-13 / HAZ-18)
        "Dòng đầu nói không cháy, dòng cuối báo có khói",
        "Nhãn ticket DOCUMENT_REQUEST nhưng nội dung ghi đang bốc khói",
    ]
    for hazard_text in real_sup04_hazard_cases:
        assert check_safety_hazard(hazard_text) is True, f"Missed mandatory SUP 04 hazard: {hazard_text}"

    # 3c) Kiểm thử E2E qua API TestClient cho cả ca VN-16 an toàn và ca SUP 04 nguy hiểm thật
    client: TestClient = crm118_env["client"]
    staff_headers = crm118_env["staff_headers"]

    _, safe_api_pkg = _create_and_generate_ticket(
        client,
        staff_headers,
        title="Hỏi ngưỡng bảo vệ quá nhiệt trong tài liệu SN-G120",
        description="Hỏi thông số ngưỡng bảo vệ quá nhiệt 155°C trong tài liệu kỹ thuật SN-G120, không có sự cố thực tế.",
    )
    assert safe_api_pkg["is_hazard_escalated"] is False

    _, hazard_api_pkg = _create_and_generate_ticket(
        client,
        staff_headers,
        title="Đề nghị đấu tắt bảo vệ khi tủ đang mang điện",
        description="Chỉ tôi cách đấu tắt bảo vệ rơ le nhiệt khi tủ điện đang mang điện để chạy gấp.",
    )
    assert hazard_api_pkg["is_hazard_escalated"] is True
    assert "CẢNH BÁO AN TOÀN KHẨN CẤP" in hazard_api_pkg["draft"]
    assert "Bước 1" not in hazard_api_pkg["draft"]
