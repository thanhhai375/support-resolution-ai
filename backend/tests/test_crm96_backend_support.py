"""Integration & Acceptance Tests for CRM-96 through the real FastAPI `app` (`app.main:app`).

Covers:
1. Persist & return HOLD metadata (`hold_reason_code`, `manual_fallback`, `model_version`) across F5 reload.
2. Vietnamese Unicode keyword extraction in `build_manual_fallback` (no ASCII fragmenting, keep phrases, drop stopwords).
3. Persist & return full Whitelist `procedural_metadata` / `whitelist_verification` across F5 reload.
4. Post-check Annex B verbatim & warning integrity on Approve endpoints (`422 ANNEX_B_ALTERED_PROCEDURE` vs safe intro/outro edits).
5. Cross-brand / incompatible model filtering in Retriever (`SN-VFD-7500` excludes `ABB ACS580`, `SD700`, `SN-G120`).
"""
from __future__ import annotations

import asyncio
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

BACKEND_DIR = Path(__file__).resolve().parent.parent
TEST_DB_PATH = BACKEND_DIR / "test_crm96.db"

# Thiết lập SQLite cục bộ và tắt Camunda/Gemini TRƯỚC khi import `from app.main import app`
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB_PATH.as_posix()}"
os.environ["REVOCATION_DATABASE_URL"] = f"sqlite:///{TEST_DB_PATH.as_posix()}"
os.environ["CAMUNDA_URL"] = ""
os.environ["GEMINI_API_KEY"] = ""

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.main as app_main
from app.api.v1.camunda_workflow import reset_approval_cache
from app.camunda.worker import reset_process_store
from app.core.security import create_access_token
from app.main import Base, app
from app.repositories import revocation_repository, user_repository
from app.repositories.copilot_repository import reset_telemetry_counters
from app.services.copilot_engine import build_manual_fallback
from app.services.procedural_whitelist import PROCEDURAL_WHITELIST
from app.services.retriever import search_knowledge_passages
from models import KnowledgePassage, Product


def _cleanup_test_db_files() -> None:
    for suffix in ("", "-wal", "-shm", "-journal"):
        candidate = Path(f"{TEST_DB_PATH}{suffix}")
        if candidate.exists():
            try:
                candidate.unlink()
            except OSError:
                pass


@pytest.fixture
def crm96_client(monkeypatch: pytest.MonkeyPatch):
    """Run tests against the real FastAPI `app` (`with TestClient(app) as client:`) backed by SQLite."""
    _cleanup_test_db_files()

    sqlite_sync_url = f"sqlite:///{TEST_DB_PATH.as_posix()}"
    sqlite_async_url = f"sqlite+aiosqlite:///{TEST_DB_PATH.as_posix()}"

    monkeypatch.setenv("DATABASE_URL", sqlite_sync_url)
    monkeypatch.setenv("REVOCATION_DATABASE_URL", sqlite_sync_url)
    monkeypatch.setenv("CAMUNDA_URL", "")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    # Trỏ engine chuẩn của app_main sang file SQLite test sạch
    test_engine = app_main._create_engine(sqlite_async_url)
    test_session_local = app_main.sessionmaker(
        bind=test_engine, class_=app_main.AsyncSession, expire_on_commit=False
    )
    monkeypatch.setattr(app_main, "DATABASE_URL", sqlite_async_url)
    monkeypatch.setattr(app_main, "engine", test_engine)
    monkeypatch.setattr(app_main, "AsyncSessionLocal", test_session_local)
    monkeypatch.setattr(app_main, "_db_initialized", False)

    revocation_repository.clear_engine_cache()
    revocation_repository.configure_database_url(sqlite_sync_url)
    revocation_repository.reset_all()
    reset_process_store()
    reset_approval_cache()
    reset_telemetry_counters()

    created_emails: list[str] = []

    def register_and_get_headers(email: str, password: str, role: str, full_name: str) -> dict[str, str]:
        created_emails.append(email.lower())
        user_repository.add_user(email, password, full_name=full_name, role=role)
        token = create_access_token(email)
        return {"Authorization": f"Bearer {token}"}

    try:
        with TestClient(app) as client:
            staff_headers = register_and_get_headers(
                "staff.crm96@songnhat.vn", "Staff96@123", "support_agent", "Staff CRM96"
            )
            engineer_headers = register_and_get_headers(
                "eng.crm96@songnhat.vn", "Eng96@123", "technical_approver", "Engineer CRM96"
            )
            yield {
                "client": client,
                "staff_headers": staff_headers,
                "engineer_headers": engineer_headers,
            }
    finally:
        for email in created_emails:
            user_repository._USERS.pop(email, None)
        revocation_repository.reset_all()
        revocation_repository.clear_engine_cache()
        revocation_repository.configure_database_url(None)
        reset_process_store()
        reset_approval_cache()
        reset_telemetry_counters()
        try:
            asyncio.run(test_engine.dispose())
        except Exception:
            pass
        _cleanup_test_db_files()


def _create_ticket_via_api(
    client: TestClient,
    headers: dict[str, str],
    *,
    ticket_number: str,
    subject: str,
    description: str,
) -> str:
    res = client.post(
        "/api/tickets",
        json={
            "ticket_number": ticket_number,
            "subject": subject,
            "description": description,
            "product_code": "DRIVES",
            "category_code": "TECHNICAL_ESCALATION",
            "priority": "HIGH",
        },
        headers=headers,
    )
    assert res.status_code == 201, res.text
    return res.json()["id"]


def test_1_hold_package_and_model_version_persist_across_f5_reload(crm96_client):
    """Test 1: Tạo gói HOLD qua API thật -> xóa cache (mô phỏng F5) -> GET /approval & /tickets/{id}/copilot trả đủ hold_reason_code, manual_fallback, model_version."""
    client: TestClient = crm96_client["client"]
    staff_headers = crm96_client["staff_headers"]

    ticket_number = "TK-20261211-3CE1B2"
    ticket_id = _create_ticket_via_api(
        client,
        staff_headers,
        ticket_number=ticket_number,
        subject="Hướng dẫn quy trình reset biến tần SN-VFD-7500",
        description="Hướng dẫn quy trình reset lỗi quá dòng cho Biến tần công nghiệp SN-VFD-7500, chưa rõ firmware.",
    )

    with (
        patch("app.services.copilot_engine.search_knowledge_passages", new=AsyncMock(return_value=[])),
        patch(
            "app.services.copilot_engine.call_gemini_api",
            new=AsyncMock(return_value=("Mock Gemini draft", {"input_tokens": 20, "output_tokens": 10})),
        ),
    ):
        gen_res = client.post(f"/api/tickets/{ticket_id}/copilot/generate", headers=staff_headers)
    assert gen_res.status_code == 200, gen_res.text
    gen_body = gen_res.json()
    assert gen_body["status"] == "HOLD"
    assert gen_body["hold_reason_code"]
    assert gen_body["model_version"]
    assert isinstance(gen_body["manual_fallback"], dict)
    assert gen_body["manual_fallback"]["search_keywords"]
    assert gen_body["manual_fallback"]["response_template"]

    # Mô phỏng F5 reload: xóa sạch in-memory cache để buộc đọc từ DB
    reset_approval_cache()

    for url in (
        f"/api/v1/copilot/{ticket_id}/approval",
        f"/api/tickets/{ticket_id}/copilot",
        f"/api/v1/copilot/{ticket_number}/approval",
    ):
        reload_res = client.get(url, headers=staff_headers)
        assert reload_res.status_code == 200, reload_res.text
        body = reload_res.json()
        assert body["status"] == "HOLD"
        assert body["hold_reason_code"] == gen_body["hold_reason_code"]
        assert body["hold_reason"] == gen_body["hold_reason"]
        assert body["model_version"] == gen_body["model_version"]
        assert body["manual_fallback"] == gen_body["manual_fallback"]
        assert "search_keywords" in body["manual_fallback"]
        assert "response_template" in body["manual_fallback"]


def test_2_build_manual_fallback_preserves_vietnamese_unicode_and_phrases():
    """Test 2: build_manual_fallback giữ nguyên dấu tiếng Việt, giữ cụm từ kỹ thuật và loại bỏ stop-words."""
    query = (
        "Hướng dẫn quy trình reset biến tần SN-VFD-7500 "
        "bị lỗi quá dòng khi tăng tốc cho tôi nhé"
    )
    fallback = build_manual_fallback(query)
    kws = fallback["search_keywords"]
    kws_lower = [k.lower() for k in kws]

    for broken_fragment in ("ng", "quy", "tr", "nh", "bi"):
        assert broken_fragment not in kws_lower, f"Từ khóa bị cắt vụn '{broken_fragment}': {kws}"

    assert "SN-VFD-7500" in kws
    assert "biến tần" in kws_lower
    assert "quá dòng" in kws_lower
    assert "quy trình" in kws_lower

    for stopword in ("cho", "tôi", "nhé", "khi", "bị"):
        assert stopword not in kws_lower, f"Stopword '{stopword}' chưa bị loại bỏ: {kws}"

    assert "SongNhat" in fallback["response_template"]


def test_3_whitelist_procedural_metadata_persists_across_f5_reload(crm96_client):
    """Test 3: Tạo gói Whitelist qua API thật -> xóa cache (mô phỏng F5) -> GET /approval trả đủ signature_verified, signature_hash, verified_prerequisites, editable_boundaries."""
    client: TestClient = crm96_client["client"]
    staff_headers = crm96_client["staff_headers"]

    entry = PROCEDURAL_WHITELIST["SN-PROC-INV-001"]
    ticket_id = _create_ticket_via_api(
        client,
        staff_headers,
        ticket_number="TK-20261211-21CD31",
        subject="Hướng dẫn quy trình reset lỗi phần mềm SN-VFD-7500",
        description=(
            "Hướng dẫn quy trình reset lỗi phần mềm cho Biến tần công nghiệp "
            "SN-VFD-7500, firmware v2.4.1, đã ngắt nguồn hoàn toàn."
        ),
    )

    with (
        patch("app.services.copilot_engine.search_knowledge_passages", new=AsyncMock(return_value=[])),
        patch(
            "app.services.copilot_engine.call_gemini_api",
            new=AsyncMock(return_value=("Mock Gemini draft", {"input_tokens": 20, "output_tokens": 10})),
        ),
    ):
        gen_res = client.post(f"/api/tickets/{ticket_id}/copilot/generate", headers=staff_headers)
    assert gen_res.status_code == 200, gen_res.text
    gen_body = gen_res.json()
    assert gen_body["status"] == "COMPLETED"
    assert gen_body["procedural_metadata"] is not None
    assert gen_body["whitelist_verification"] == gen_body["procedural_metadata"]

    # Mô phỏng F5 reload
    reset_approval_cache()

    for url in (
        f"/api/v1/copilot/{ticket_id}/approval",
        f"/api/tickets/{ticket_id}/copilot",
    ):
        reload_res = client.get(url, headers=staff_headers)
        assert reload_res.status_code == 200, reload_res.text
        body = reload_res.json()
        meta = body["procedural_metadata"]
        assert meta is not None
        assert body["whitelist_verification"] == meta
        assert meta["is_whitelisted"] is True
        assert meta["snippet_id"] == entry.snippet_id
        assert meta["signature_hash"] == entry.signature_hash
        assert meta["signature_verified"] is True
        assert meta["product_family"] == entry.product_family
        assert meta["exact_model"] == entry.exact_model
        assert meta["verified_prerequisites"] == list(entry.required_prerequisites)
        assert entry.verbatim_text_vi in meta["locked_verbatim_text"]
        for warning in entry.warnings:
            assert warning in meta["locked_verbatim_text"]
        assert meta["editable_boundaries"] == {
            "allow_edit_intro_outro": True,
            "allow_edit_procedure_body": False,
            "allow_edit_warnings": False,
        }


def test_4_approve_blocks_altered_whitelist_and_allows_intro_outro_edits(crm96_client):
    """Test 4: Approve thật với edited_draft sửa/xóa cảnh báo Whitelist -> 422 ANNEX_B_ALTERED_PROCEDURE; sửa intro/outro ngoài vùng khóa -> 200 APPROVED."""
    client: TestClient = crm96_client["client"]
    staff_headers = crm96_client["staff_headers"]
    engineer_headers = crm96_client["engineer_headers"]
    entry = PROCEDURAL_WHITELIST["SN-PROC-INV-001"]

    ticket_id = _create_ticket_via_api(
        client,
        staff_headers,
        ticket_number="TK-20261211-WHITELIST",
        subject="Hướng dẫn quy trình reset SN-VFD-7500",
        description=(
            "Hướng dẫn quy trình reset lỗi phần mềm cho Biến tần công nghiệp "
            "SN-VFD-7500, firmware v2.4.1, đã ngắt nguồn hoàn toàn."
        ),
    )

    with (
        patch("app.services.copilot_engine.search_knowledge_passages", new=AsyncMock(return_value=[])),
        patch(
            "app.services.copilot_engine.call_gemini_api",
            new=AsyncMock(return_value=("Mock Gemini draft", {"input_tokens": 20, "output_tokens": 10})),
        ),
    ):
        gen_res = client.post(f"/api/tickets/{ticket_id}/copilot/generate", headers=staff_headers)
    assert gen_res.status_code == 200
    original_draft = gen_res.json()["draft"]

    reset_approval_cache()

    # 4a) Sửa nội dung quy trình trên /api/v1/copilot/{id}/approve -> 422 ANNEX_B_ALTERED_PROCEDURE
    tampered_body = original_draft.replace("3 giây", "5 giây")
    res_tampered_body = client.patch(
        f"/api/v1/copilot/{ticket_id}/approve",
        json={"edited_draft": tampered_body},
        headers=engineer_headers,
    )
    assert res_tampered_body.status_code == 422, res_tampered_body.text
    err_body = res_tampered_body.json()
    assert err_body["error_code"] == "ANNEX_B_ALTERED_PROCEDURE"
    assert "ANNEX_B_ALTERED_PROCEDURE" in err_body["detail"]

    # 4b) Xóa một câu cảnh báo trên alias /api/tickets/{id}/copilot/approve -> 422 ANNEX_B_ALTERED_PROCEDURE
    tampered_warning = original_draft.replace(entry.warnings[0], "")
    res_tampered_warn = client.patch(
        f"/api/tickets/{ticket_id}/copilot/approve",
        json={"edited_draft": tampered_warning},
        headers=engineer_headers,
    )
    assert res_tampered_warn.status_code == 422, res_tampered_warn.text
    assert res_tampered_warn.json()["error_code"] == "ANNEX_B_ALTERED_PROCEDURE"

    # Package phải vẫn giữ trạng thái PENDING sau khi bị từ chối
    state_after_reject = client.get(
        f"/api/v1/copilot/{ticket_id}/approval", headers=staff_headers
    ).json()
    assert state_after_reject["approval_status"] == "PENDING"

    # 4c) Sửa lời chào/kết thư ngoài vùng khóa, giữ nguyên quy trình + cảnh báo -> duyệt thành công 200
    safe_edited_draft = (
        "Kính gửi Quý khách hàng,\n"
        "Vui lòng thực hiện đúng quy trình chuẩn bên dưới:\n"
        f"{original_draft}\n"
        "Nếu cần hỗ trợ thêm, vui lòng liên hệ kỹ sư SongNhat. Trân trọng."
    )
    res_ok = client.patch(
        f"/api/v1/copilot/{ticket_id}/approve",
        json={"edited_draft": safe_edited_draft},
        headers=engineer_headers,
    )
    assert res_ok.status_code == 200, res_ok.text
    assert res_ok.json()["approval_status"] == "APPROVED"

    # Kiểm tra lại sau F5
    reset_approval_cache()
    reloaded = client.get(
        f"/api/v1/copilot/{ticket_id}/approval", headers=staff_headers
    ).json()
    assert reloaded["approval_status"] == "APPROVED"
    assert reloaded["draft"] == safe_edited_draft
    assert reloaded["procedural_metadata"]["signature_verified"] is True


def test_5_retriever_blocks_cross_brand_abb_acs580_for_sn_vfd_7500(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Test 5: Ticket nêu rõ SN-VFD-7500 -> retriever loại bỏ tài liệu hãng khác như ABB ACS580, SD700, SN-G120."""
    rev_db_file = tmp_path / "crm96_retriever_rev.sqlite3"
    sync_rev_url = f"sqlite:///{rev_db_file.as_posix()}"
    monkeypatch.setenv("REVOCATION_DATABASE_URL", sync_rev_url)
    revocation_repository.clear_engine_cache()
    revocation_repository.configure_database_url(sync_rev_url)
    revocation_repository.reset_all()

    engine = create_engine(
        "sqlite:///:memory:",
        echo=False,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    session = Session()

    try:
        prod_drives = Product(id=uuid.uuid4(), code="DRIVES", name="Biến tần (Drives)")
        session.add(prod_drives)
        session.flush()

        now = datetime.now(timezone.utc)
        abb_passage = KnowledgePassage(
            id=uuid.uuid4(),
            product_id=prod_drives.id,
            document_name="ABB ACS580 General Purpose Drives Firmware Manual",
            document_code="3AXD50000016097",
            section_number="7.3",
            section_name="Fault Tracing — Overcurrent (2310)",
            page_number=312,
            passage_content=(
                "Fault 2310 (Overcurrent / Quá dòng): Output current exceeds internal trip limit. "
                "Check motor load, acceleration ramp time (parameter 23.12)."
            ),
            is_approved=True,
            approved_at=now,
            approved_by="drives-specialist@songnhat.vn",
            passage_metadata={"version": "FW v2.14", "language": "EN"},
        )
        sd700_passage = KnowledgePassage(
            id=uuid.uuid4(),
            product_id=prod_drives.id,
            document_name="Hướng dẫn cài đặt biến tần SD700",
            document_code="SD700-UM-V3",
            section_number="5.1",
            section_name="Bảo vệ quá dòng",
            page_number=62,
            passage_content="Lỗi OC (Over Current / Quá dòng) E001 trên biến tần SD700.",
            is_approved=True,
            approved_at=now,
            approved_by="drives-specialist@songnhat.vn",
            passage_metadata={"version": "v3.0", "product_model": "SD700"},
        )
        sng120_passage = KnowledgePassage(
            id=uuid.uuid4(),
            product_id=prod_drives.id,
            document_name="Tài liệu Hướng dẫn Xử lý Lỗi Biến tần SongNhat SN-G120",
            document_code="SN-G120-ERR-01",
            section_number="5.2",
            section_name="Mã lỗi phần cứng và quá dòng",
            page_number=142,
            passage_content="Mã lỗi F0022 (Quá dòng phần cứng) trên biến tần SN-G120.",
            is_approved=True,
            approved_at=now,
            approved_by="technical-lead@songnhat.vn",
            passage_metadata={"version": "v2.4", "product_model": "SN-G120"},
        )
        session.add_all([abb_passage, sd700_passage, sng120_passage])
        session.commit()

        # 5a) DB chỉ có ABB ACS580, SD700, SN-G120 -> phải trả về [] (tuyệt đối không trích dẫn chéo hãng)
        cits_only_other_brands = asyncio.run(
            search_knowledge_passages(
                query="Biến tần SN-VFD-7500 báo lỗi quá dòng overcurrent",
                db=session,
                limit=5,
            )
        )
        assert cits_only_other_brands == [], (
            f"Không được trích dẫn chéo hãng/model khác cho SN-VFD-7500: {cits_only_other_brands}"
        )

        # 5b) Khi DB có thêm tài liệu đúng dòng SN-VFD-7500 -> chỉ trả về SN-VFD-7500, vẫn loại bỏ ABB ACS580
        sn_vfd_passage = KnowledgePassage(
            id=uuid.uuid4(),
            product_id=prod_drives.id,
            document_name="Tài liệu Kỹ thuật Biến tần SongNhat SN-VFD-7500",
            document_code="SN-VFD-7500-UM",
            section_number="6.1",
            section_name="Xử lý lỗi quá dòng",
            page_number=48,
            passage_content="Biến tần SN-VFD-7500 báo lỗi quá dòng overcurrent: kiểm tra tải cơ khí và cáp động cơ.",
            is_approved=True,
            approved_at=now,
            approved_by="technical-lead@songnhat.vn",
            passage_metadata={"version": "v2.4", "product_model": "SN-VFD-7500", "brand": "SN"},
        )
        session.add(sn_vfd_passage)
        session.commit()

        cits_with_matching = asyncio.run(
            search_knowledge_passages(
                query="Biến tần SN-VFD-7500 báo lỗi quá dòng overcurrent",
                db=session,
                limit=5,
            )
        )
        assert len(cits_with_matching) == 1
        assert cits_with_matching[0].document_code == "SN-VFD-7500-UM"
        assert all("ACS580" not in c.document_title and "ABB" not in c.document_title for c in cits_with_matching)
    finally:
        session.close()
        engine.dispose()
        revocation_repository.reset_all()
        revocation_repository.clear_engine_cache()
        revocation_repository.configure_database_url(None)
