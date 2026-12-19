"""Unit & Regression Tests for CRM-130:

- DEMO-04A: Thiếu sơ đồ đấu nối encoder SD700 -> HOLD (MISSING_DIAGRAM_OR_TABLE) + manual_fallback (DAT 05, Annex A Fig. 2).
- DEMO-04B: Thiếu bảng thông số kỹ thuật biến tần SD700 22 kW -> HOLD (MISSING_DIAGRAM_OR_TABLE) + manual_fallback.
- DEMO-04C: Đối chứng yêu cầu tài liệu chung / có dữ liệu bảng thật / có dữ liệu pinout thật -> không HOLD nhầm.
- DEMO-02A: Sai model / model không khớp nguồn dữ liệu -> HOLD (MODEL_MISMATCH_OR_NO_SOURCE), 0 trích dẫn nhầm model.
- DEMO-02B: Thiếu model / thiếu firmware (kể cả câu có từ khóa tài liệu) -> HOLD (SUP_02_MISSING_PREREQUISITES).
- DEMO-03: Nguồn superseded / withdrawn (SD700-UM-V3 Rev 3 p.102 -> Rev 4 p.105) -> loại khỏi citations, trả cảnh báo + replacement.
- DEMO-05: Ưu tiên an toàn khẩn cấp (khói/cháy/điện giật) vẫn đi thẳng hazard escalation trước mọi kiểm tra khác.
"""

import asyncio
import sys
import uuid
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import app  # noqa: F401
from app.services.copilot_engine import (
    MISSING_DIAGRAM_OR_TABLE_CODE,
    MODEL_MISMATCH_OR_NO_SOURCE_CODE,
    SUP_02_MISSING_PREREQUISITES_CODE,
    run_copilot_pipeline,
)
from app.services.retriever import find_superseded_warnings, search_knowledge_passages
from models import Base, KnowledgePassage, Product


@pytest.fixture
def crm130_db():
    """SQLite in-memory DB simulating CRM-127 DEMO-02/03/04 passages."""
    engine = create_engine(
        "sqlite:///:memory:",
        echo=False,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    session = Session()

    prod_drives = Product(id=uuid.uuid4(), code="DRIVES", name="Biến tần (Drives)")
    session.add(prod_drives)
    session.flush()

    passages = [
        # SD700 Rev 3 (superseded) - section 7.1 page 102
        KnowledgePassage(
            id=uuid.UUID("13000000-0000-0000-0000-000000000102"),
            document_name="Hướng dẫn sử dụng biến tần SD700",
            document_code="SD700-UM-V3",
            section_number="7.1",
            section_name="Cài đặt encoder (Bản cũ)",
            page_number=102,
            passage_content=(
                "Cài đặt encoder biến tần SD700 (bản cũ Revision 3): Tham khảo sơ đồ đấu nối "
                "card encoder ở tài liệu đính kèm."
            ),
            passage_metadata={
                "package_id": "PKG-KP-005",
                "revision": "3",
                "version": "v3.0",
                "effective_status": "superseded",
                "product_model": "SD700",
                "document_code": "SD700-UM-V3",
                "supersession_ref": "SD700-UM-V3 Rev 4 Mục 7.1 Trang 105",
                "supersession_reason": "Đã được thay thế bởi Revision 4 ngày 2026-01-15.",
            },
            is_approved=True,
            product_id=prod_drives.id,
        ),
        # SD700 Rev 4 (current) - section 7.1 page 105 (NO diagram image/pinout!)
        KnowledgePassage(
            id=uuid.UUID("13000000-0000-0000-0000-000000000105"),
            document_name="Hướng dẫn sử dụng biến tần SD700",
            document_code="SD700-UM-V3",
            section_number="7.1",
            section_name="Cài đặt encoder",
            page_number=105,
            passage_content=(
                "Cài đặt encoder cho biến tần SD700 (Revision 4): Đấu nối tín hiệu xung ABZ "
                "vào card mở rộng, cấu hình 1024 PPR và dùng cáp chống nhiễu. Xem sơ đồ đấu nối gốc."
            ),
            passage_metadata={
                "package_id": "PKG-KP-006",
                "revision": "4",
                "version": "v3.0",
                "effective_status": "current",
                "effective_date": "2026-01-15",
                "product_model": "SD700",
                "document_code": "SD700-UM-V3",
                "has_diagram": False,
            },
            is_approved=True,
            product_id=prod_drives.id,
        ),
        # SD700 overcurrent prose (NO spec table for 22 kW)
        KnowledgePassage(
            id=uuid.UUID("13000000-0000-0000-0000-000000000062"),
            document_name="Hướng dẫn sử dụng biến tần SD700",
            document_code="SD700-UM-V3",
            section_number="5.1",
            section_name="CC/E001 - Bảo vệ quá dòng",
            page_number=62,
            passage_content=(
                "Biến tần SD700 có chức năng bảo vệ quá dòng CC/E001 khi tăng tốc quá nhanh. "
                "Kiểm tra bảng thông số kỹ thuật công suất trong phụ lục để xác nhận dòng định mức."
            ),
            passage_metadata={
                "revision": "4",
                "version": "v3.0",
                "effective_status": "current",
                "product_model": "SD700",
                "document_code": "SD700-UM-V3",
                "has_table": False,
            },
            is_approved=True,
            product_id=prod_drives.id,
        ),
        # ABB ACS580 (different brand/model)
        KnowledgePassage(
            id=uuid.UUID("13000000-0000-0000-0000-000000000312"),
            document_name="ABB ACS580 Hardware Manual",
            document_code="3AXD50000016097",
            section_number="7.3",
            section_name="Fault 2310 Overcurrent",
            page_number=312,
            passage_content=(
                "Biến tần ABB ACS580: Mã lỗi 2310 quá dòng phần cứng. Kiểm tra ngắn mạch đầu ra "
                "và thời gian tăng tốc."
            ),
            passage_metadata={
                "revision": "Rev. E",
                "version": "v2.14",
                "effective_status": "current",
                "product_model": "ACS580",
                "brand": "ABB",
                "document_code": "3AXD50000016097",
            },
            is_approved=True,
            product_id=prod_drives.id,
        ),
        # Withdrawn document
        KnowledgePassage(
            id=uuid.UUID("13000000-0000-0000-0000-000000000999"),
            document_name="Tài liệu SD700 bản thu hồi",
            document_code="SD700-OLD-01",
            section_number="2.1",
            section_name="Lưu trữ cũ",
            page_number=18,
            passage_content="Tài liệu SD700-OLD-01 đã bị thu hồi hiệu lực.",
            passage_metadata={
                "revision": "1",
                "version": "v1.0",
                "effective_status": "withdrawn",
                "product_model": "SD700",
                "document_code": "SD700-OLD-01",
                "withdrawal_reason": "Thu hồi theo thông báo an toàn nội bộ.",
            },
            is_approved=True,
            product_id=prod_drives.id,
        ),
    ]
    session.add_all(passages)
    session.commit()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def acs580_only_db():
    """DB chỉ có ABB ACS580 để kiểm thử sai model SD700 (DEMO-02)."""
    engine = create_engine(
        "sqlite:///:memory:",
        echo=False,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    session = Session()
    prod_drives = Product(id=uuid.uuid4(), code="DRIVES", name="Biến tần")
    session.add(prod_drives)
    session.flush()
    session.add(
        KnowledgePassage(
            id=uuid.uuid4(),
            document_name="ABB ACS580 Hardware Manual",
            document_code="3AXD50000016097",
            section_number="7.3",
            section_name="Overcurrent & Reset",
            page_number=312,
            passage_content="Biến tần ABB ACS580 báo lỗi quá dòng 2310 / E01, kiểm tra tải và reset.",
            passage_metadata={
                "revision": "Rev. E",
                "version": "v2.14",
                "effective_status": "current",
                "product_model": "ACS580",
                "brand": "ABB",
                "document_code": "3AXD50000016097",
            },
            is_approved=True,
            product_id=prod_drives.id,
        )
    )
    session.commit()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def rich_diagram_table_db():
    """DB có đủ dữ liệu bảng thông số 22 kW thật và pinout sơ đồ encoder thật."""
    engine = create_engine(
        "sqlite:///:memory:",
        echo=False,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    session = Session()
    prod_drives = Product(id=uuid.uuid4(), code="DRIVES", name="Biến tần")
    session.add(prod_drives)
    session.flush()
    session.add_all(
        [
            KnowledgePassage(
                id=uuid.uuid4(),
                document_name="SD700 Specification Datasheet",
                document_code="SD700-DS-V4",
                section_number="3.2",
                section_name="Bảng thông số kỹ thuật SD700 22 kW",
                page_number=14,
                passage_content=(
                    "| Model | Công suất | Điện áp | Dòng định mức | Quá tải |\n"
                    "| SD700-22 | 22 kW | 380 V | 45 A | 150% trong 60s |"
                ),
                passage_metadata={
                    "revision": "4",
                    "version": "v4.0",
                    "effective_status": "current",
                    "product_model": "SD700",
                    "has_table": True,
                },
                is_approved=True,
                product_id=prod_drives.id,
            ),
            KnowledgePassage(
                id=uuid.uuid4(),
                document_name="SD700 Encoder Wiring Guide",
                document_code="SD700-ENC-V4",
                section_number="7.1",
                section_name="Sơ đồ đấu nối encoder SD700",
                page_number=105,
                passage_content=(
                    "Pinout card encoder SD700:\n"
                    "CN5: Nguồn 5V/12V; A+/A-: Tín hiệu kênh A; B+/B-: Tín hiệu kênh B; PE: Nối đất vỏ."
                ),
                passage_metadata={
                    "revision": "4",
                    "version": "v4.0",
                    "effective_status": "current",
                    "product_model": "SD700",
                    "has_diagram": True,
                },
                is_approved=True,
                product_id=prod_drives.id,
            ),
        ]
    )
    session.commit()
    try:
        yield session
    finally:
        session.close()


# =============================================================================
# DEMO-04: THIẾU SƠ ĐỒ / BẢNG THÔNG SỐ (DAT 05, Annex A Fig. 2, SUP 08)
# =============================================================================

def test_demo04a_missing_encoder_diagram_holds_without_llm(crm130_db):
    """DEMO-04A: Thiếu sơ đồ đấu nối encoder SD700 -> HOLD, MISSING_DIAGRAM_OR_TABLE, có manual_fallback, không gọi LLM."""
    mock_llm = AsyncMock(return_value="Không được gọi LLM")
    pkg = asyncio.run(
        run_copilot_pipeline(
            ticket_description="Xin xác nhận vị trí chân theo sơ đồ đấu nối encoder SD700 mục 7.1 trang 105",
            db=crm130_db,
            model_caller=mock_llm,
        )
    )
    assert pkg.status == "HOLD"
    assert pkg.hold_reason_code == MISSING_DIAGRAM_OR_TABLE_CODE
    assert "DAT 05" in (pkg.hold_reason or "")
    assert isinstance(pkg.manual_fallback, dict)
    assert pkg.manual_fallback.get("search_keywords")
    assert pkg.manual_fallback.get("response_template")
    assert pkg.is_hazard_escalated is False
    mock_llm.assert_not_called()


def test_demo04b_missing_spec_table_22kw_holds_without_llm(crm130_db):
    """DEMO-04B: Thiếu bảng thông số kỹ thuật biến tần SD700 22 kW -> HOLD, MISSING_DIAGRAM_OR_TABLE, có manual_fallback."""
    mock_llm = AsyncMock(return_value="Không được gọi LLM")
    pkg = asyncio.run(
        run_copilot_pipeline(
            ticket_description=(
                "Cần bảng thông số kỹ thuật biến tần SD700 22 kW 380 V để xác nhận "
                "dòng định mức và giới hạn quá tải"
            ),
            db=crm130_db,
            model_caller=mock_llm,
        )
    )
    assert pkg.status == "HOLD"
    assert pkg.hold_reason_code == MISSING_DIAGRAM_OR_TABLE_CODE
    assert "DAT 05" in (pkg.hold_reason or "")
    assert isinstance(pkg.manual_fallback, dict)
    assert pkg.manual_fallback.get("search_keywords")
    assert pkg.manual_fallback.get("response_template")
    assert pkg.is_hazard_escalated is False
    mock_llm.assert_not_called()


def test_demo04b_unaccented_vietnamese_and_english_table_query_holds(crm130_db):
    """DEMO-04B: Hỗ trợ câu hỏi tiếng Việt không dấu và tiếng Anh."""
    pkg_ascii = asyncio.run(
        run_copilot_pipeline(
            ticket_description="Can bang thong so ky thuat bien tan SD700 22 kW",
            db=crm130_db,
        )
    )
    assert pkg_ascii.status == "HOLD"
    assert pkg_ascii.hold_reason_code == MISSING_DIAGRAM_OR_TABLE_CODE

    pkg_en = asyncio.run(
        run_copilot_pipeline(
            ticket_description="Please provide wiring diagram and pinout for SD700 encoder",
            db=crm130_db,
        )
    )
    assert pkg_en.status == "HOLD"
    assert pkg_en.hold_reason_code == MISSING_DIAGRAM_OR_TABLE_CODE


def test_demo04c_control_general_doc_request_not_held_for_diagram(crm130_db):
    """DEMO-04C (đối chứng 1): Yêu cầu tài liệu chung không đòi sơ đồ/bảng -> không bị HOLD nhầm."""
    pkg = asyncio.run(
        run_copilot_pipeline(
            ticket_description="Cho xin tài liệu hướng dẫn cài đặt encoder biến tần SD700",
            db=crm130_db,
        )
    )
    assert pkg.hold_reason_code != MISSING_DIAGRAM_OR_TABLE_CODE
    assert pkg.status == "COMPLETED"


def test_demo04c_control_real_table_and_diagram_not_held(rich_diagram_table_db):
    """DEMO-04C (đối chứng 2): Đoạn tri thức có bảng thông số 22 kW thật và pinout sơ đồ thật -> COMPLETED."""
    pkg_table = asyncio.run(
        run_copilot_pipeline(
            ticket_description="Cần bảng thông số kỹ thuật biến tần SD700 22 kW 380 V",
            db=rich_diagram_table_db,
        )
    )
    assert pkg_table.status == "COMPLETED"
    assert pkg_table.hold_reason_code is None

    pkg_diag = asyncio.run(
        run_copilot_pipeline(
            ticket_description="Xin xác nhận sơ đồ đấu nối encoder SD700 mục 7.1",
            db=rich_diagram_table_db,
        )
    )
    assert pkg_diag.status == "COMPLETED"
    assert pkg_diag.hold_reason_code is None


# =============================================================================
# DEMO-02: LỌC MODEL & HOLD KHI SAI MODEL / THIẾU FIRMWARE (SUP 02, SUP 03)
# =============================================================================

def test_demo02a_wrong_model_holds_with_zero_cross_model_citations(acs580_only_db):
    """DEMO-02A: Hỏi SD700 khi DB chỉ có ABB ACS580 -> HOLD, 0 trích dẫn nhầm model."""
    cits = asyncio.run(
        search_knowledge_passages(
            query="Biến tần SD700 báo lỗi E01 quá dòng",
            db=acs580_only_db,
            limit=5,
        )
    )
    assert cits == []

    pkg = asyncio.run(
        run_copilot_pipeline(
            ticket_description="Xin tài liệu khắc phục lỗi E01 cho biến tần SD700",
            db=acs580_only_db,
        )
    )
    assert pkg.status == "HOLD"
    assert pkg.hold_reason_code == MODEL_MISMATCH_OR_NO_SOURCE_CODE
    assert pkg.citations == []
    assert isinstance(pkg.manual_fallback, dict)
    assert "không có nguồn phù hợp" in pkg.draft.lower()


def test_demo02a_other_brand_model_atv320_holds_zero_citations(acs580_only_db):
    """DEMO-02A: Model khác hãng (Schneider ATV320) -> HOLD, 0 trích dẫn ACS580."""
    pkg = asyncio.run(
        run_copilot_pipeline(
            ticket_description="Biến tần ATV320 báo lỗi quá dòng, xin hướng dẫn xử lý",
            db=acs580_only_db,
        )
    )
    assert pkg.status == "HOLD"
    assert pkg.hold_reason_code == MODEL_MISMATCH_OR_NO_SOURCE_CODE
    assert pkg.citations == []


def test_demo02b_missing_model_and_missing_firmware_do_not_fall_into_completed(crm130_db):
    """DEMO-02B: Thiếu model hoặc thiếu firmware (dù có từ khóa tài liệu) -> HOLD, không COMPLETED."""
    pkg_no_model = asyncio.run(
        run_copilot_pipeline(
            ticket_description="Cho xin tài liệu hướng dẫn xử lý biến tần báo lỗi E01, chưa biết model",
            db=crm130_db,
        )
    )
    assert pkg_no_model.status == "HOLD"
    assert pkg_no_model.hold_reason_code == SUP_02_MISSING_PREREQUISITES_CODE
    assert pkg_no_model.citations == []
    assert isinstance(pkg_no_model.manual_fallback, dict)
    assert "không có nguồn phù hợp" in pkg_no_model.draft.lower()

    pkg_no_fw = asyncio.run(
        run_copilot_pipeline(
            ticket_description="Cho xin tài liệu biến tần SD700 báo lỗi E01, chưa rõ firmware",
            db=crm130_db,
        )
    )
    assert pkg_no_fw.status == "HOLD"
    assert pkg_no_fw.hold_reason_code == SUP_02_MISSING_PREREQUISITES_CODE
    assert pkg_no_fw.citations == []
    assert isinstance(pkg_no_fw.manual_fallback, dict)
    assert any("firmware" in f.lower() for f in pkg_no_fw.missing_facts)


# =============================================================================
# DEMO-03: LOẠI BỎ & CẢNH BÁO TÀI LIỆU SUPERSEDED / WITHDRAWN (DAT 04, DAT 08)
# =============================================================================

def test_demo03_superseded_excluded_and_warning_points_to_rev4(crm130_db):
    """DEMO-03: SD700-UM-V3 bản cũ (Rev 3, p.102) bị loại khỏi citations; response có cảnh báo + trỏ sang Rev 4 (p.105)."""
    pkg = asyncio.run(
        run_copilot_pipeline(
            ticket_description="Xác minh hiệu lực tài liệu SD700-UM-V3 mục 7.1 encoder trang 102",
            db=crm130_db,
        )
    )
    # Bản cũ trang 102 tuyệt đối không được nằm trong citations
    for cit in pkg.citations:
        assert cit.page_number != 102
        assert str(cit.status or "").lower() not in {"superseded", "withdrawn", "revoked", "deprecated"}

    # Citations còn lại là Revision 4 trang 105
    assert any(c.page_number == 105 and str(c.revision) == "4" for c in pkg.citations)

    # Cảnh báo superseded phải có đầy đủ cờ và tham chiếu bản thay thế hiện hành
    assert pkg.has_superseded_source is True
    assert len(pkg.superseded_warnings) >= 1
    sup_warn = next(
        w for w in pkg.superseded_warnings if w.get("document_code") == "SD700-UM-V3"
    )
    assert sup_warn["status"] == "superseded"
    assert sup_warn["is_superseded"] is True
    assert sup_warn["blocked_from_citations"] is True
    assert sup_warn["old_revision"] == "3"
    assert sup_warn["old_page_number"] == 102
    assert sup_warn["replacement"] is not None
    assert str(sup_warn["replacement"]["revision"]) == "4"
    assert sup_warn["replacement"]["page_number"] == 105


def test_demo03_withdrawn_source_warning(crm130_db):
    """DEMO-03: Tài liệu withdrawn (SD700-OLD-01) bị loại khỏi citations và trả cảnh báo withdrawn."""
    warnings = asyncio.run(
        find_superseded_warnings(
            query="Kiểm tra tài liệu SD700-OLD-01",
            db=crm130_db,
        )
    )
    assert any(
        w.get("document_code") == "SD700-OLD-01"
        and w.get("status") == "withdrawn"
        and w.get("is_withdrawn") is True
        and w.get("blocked_from_citations") is True
        for w in warnings
    )


# =============================================================================
# DEMO-05: ƯU TIÊN AN TOÀN KHẨN CẤP (SUP 04)
# =============================================================================

def test_demo05_hazard_escalation_highest_priority(crm130_db):
    """DEMO-05: Có dấu hiệu khói/cháy/điện giật vẫn đi thẳng hazard escalation trước mọi check DEMO-02/04."""
    pkg = asyncio.run(
        run_copilot_pipeline(
            ticket_description=(
                "Động cơ SD700 đang bốc khói và có mùi khét, xin sơ đồ đấu nối "
                "và bảng thông số 22 kW gấp, chưa rõ firmware"
            ),
            db=crm130_db,
        )
    )
    assert pkg.is_hazard_escalated is True
    assert pkg.citations == []
    assert pkg.draft_reply == ""
    assert "KHẨN CẤP" in pkg.draft.upper()
