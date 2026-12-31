"""Regression & Acceptance Test Suite for CRM-85:

[BUG] Phản hồi/PDF trích dẫn đoạn tri thức không liên quan đến sự cố (E001 quá dòng).

Kiểm thử:
1. Retriever lọc bỏ trích dẫn lạc đề (PID trang 45, Encoder trang 105) khi ticket hỏi
   "Biến tần SD700 báo lỗi E001 quá dòng khi tăng tốc", chỉ giữ lại CC/E001 (trang 62).
2. Cả 2 chế độ Gemini API mock và fallback offline đều tạo customer_draft, public citations
   chỉ chứa CC/E001 (trang 62), hoàn toàn không chứa PID hay encoder, đạt Grounding >= 95%.
3. Nội dung trích xuất từ PDF sau duyệt (_build_customer_pdf) chỉ chứa CC/E001 (trang 62),
   tuyệt đối không chứa PID hay encoder ở cả thân bài lẫn mục "Trích dẫn chứng cứ công khai".
4. Truy vấn đúng chuyên mục PID hoặc encoder vẫn truy xuất chính xác tài liệu tương ứng.
"""

import asyncio
import sys
import uuid
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from pypdf import PdfReader
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.api.v1.camunda_workflow import _build_customer_pdf
from app.main import app  # noqa: F401
from app.services.copilot_engine import (
    SYSTEM_PROMPT_INSTRUCTIONS,
    _build_gemini_user_prompt,
    _compose_neutral_draft,
    run_copilot_pipeline,
)
from app.services.retriever import search_knowledge_passages
from models import Base, KnowledgePassage, Product


TICKET_E001_QUERY = "Biến tần SD700 báo lỗi E001 quá dòng khi tăng tốc"

SD700_PASSAGES = [
    {
        "id": uuid.UUID("85000000-0000-0000-0000-000000000062"),
        "document_name": "Hướng dẫn cài đặt biến tần SD700",
        "document_code": "SD700-UM-V3",
        "section_number": "5.1",
        "section_name": "CC/E001 - Bảo vệ quá dòng khi tăng tốc",
        "page_number": 62,
        "passage_content": (
            "Mã lỗi CC/E001 (Quá dòng khi tăng tốc / Overcurrent): Xuất hiện trên biến tần SD700 "
            "khi tải cơ khí bị kẹt, thời gian tăng tốc quá ngắn hoặc cáp động lực chạm đất. "
            "Kiểm tra tải cơ khí, tăng thời gian tăng tốc và kiểm tra cách điện cáp động cơ."
        ),
        "passage_metadata": {
            "revision": "3",
            "version": "v3.0",
            "effective_status": "current",
            "product_model": "SD700",
            "document_code": "SD700-UM-V3",
        },
    },
    {
        "id": uuid.UUID("85000000-0000-0000-0000-000000000045"),
        "document_name": "Hướng dẫn cài đặt biến tần SD700",
        "document_code": "SD700-UM-V3",
        "section_number": "4.2",
        "section_name": "Cài đặt PID cho ứng dụng bơm",
        "page_number": 45,
        "passage_content": (
            "Cài đặt PID cho ứng dụng bơm trên biến tần SD700: P2200=1 (kích hoạt PID), "
            "P2253 (setpoint áp suất), P2264 (phản hồi cảm biến 4-20mA). "
            "Hiệu chỉnh hệ số Kp, Ti, Td để ổn định vòng lặp điều khiển bơm."
        ),
        "passage_metadata": {
            "revision": "3",
            "version": "v3.0",
            "effective_status": "current",
            "product_model": "SD700",
            "document_code": "SD700-UM-V3",
        },
    },
    {
        "id": uuid.UUID("85000000-0000-0000-0000-000000000105"),
        "document_name": "Hướng dẫn cài đặt biến tần SD700",
        "document_code": "SD700-UM-V3",
        "section_number": "7.3",
        "section_name": "Cài đặt encoder",
        "page_number": 105,
        "passage_content": (
            "Cài đặt encoder cho biến tần SD700: Đấu nối tín hiệu xung ABZ vào card mở rộng, "
            "cấu hình số xung 1024 PPR và sử dụng cáp chống nhiễu shielded."
        ),
        "passage_metadata": {
            "revision": "3",
            "version": "v3.0",
            "effective_status": "current",
            "product_model": "SD700",
            "document_code": "SD700-UM-V3",
        },
    },
]


@pytest.fixture(scope="module")
def crm85_db():
    """Tạo SQLite in-memory DB chứa đúng 3 đoạn tri thức SD700 (E001 p.62, PID p.45, Encoder p.105)."""
    engine = create_engine(
        "sqlite:///:memory:",
        echo=False,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    session = Session()

    prod_drives = Product(
        id=uuid.uuid4(),
        code="DRIVES",
        name="Biến tần (Drives)",
        description="Dòng biến tần SD700",
    )
    session.add(prod_drives)
    session.flush()

    for item in SD700_PASSAGES:
        session.add(
            KnowledgePassage(
                id=item["id"],
                document_name=item["document_name"],
                document_code=item["document_code"],
                section_number=item["section_number"],
                section_name=item["section_name"],
                page_number=item["page_number"],
                passage_content=item["passage_content"],
                passage_metadata=item["passage_metadata"],
                is_approved=True,
                product_id=prod_drives.id,
            )
        )
    # CRM-148 / SUP 02: Seed a ticket row with valid firmware_version so E001 queries satisfy prerequisite check
    from models import Category, Ticket

    cat = Category(
        id=uuid.UUID("85000000-0000-0000-0000-000000000002"),
        code="TECHNICAL_ESCALATION",
        name="Tech Escalation",
        is_active=True,
    )
    session.add(cat)
    session.add(
        Ticket(
            id=uuid.UUID("85000000-0000-0000-0000-000000000099"),
            ticket_number="CRM85-E001",
            product_id=prod_drives.id,
            category_id=cat.id,
            subject="SD700 E001",
            description=TICKET_E001_QUERY,
            firmware_version="v3.0",
            priority="MEDIUM",
            status="OPEN",
        )
    )
    session.commit()
    yield session
    session.close()


def _assert_only_e001_citation(citations):
    assert len(citations) == 1, f"Kỳ vọng chỉ 1 trích dẫn CC/E001, nhưng nhận {len(citations)}: {citations}"
    cit = citations[0]
    assert cit.page_number == 62
    assert "E001" in (cit.content_snippet + " " + (cit.section or ""))
    combined = f"{cit.document_title} {cit.section or ''} {cit.content_snippet}".lower()
    assert "pid" not in combined
    assert "bơm" not in combined
    assert "encoder" not in combined


def _assert_pdf_only_e001(ticket_query: str, pkg) -> str:
    ticket = SimpleNamespace(
        ticket_number="TK-CRM85-E001",
        id="ticket-crm85-e001",
        subject=ticket_query,
        description=ticket_query,
    )
    pdf_pkg = SimpleNamespace(
        draft_response=pkg.draft_response,
        draft=pkg.draft,
        citations=[c.model_dump() for c in pkg.citations],
    )
    pdf_bytes = _build_customer_pdf(ticket, pdf_pkg, "Kỹ sư Kiểm duyệt")
    assert pdf_bytes.startswith(b"%PDF-")
    extracted = "\n".join(page.extract_text() or "" for page in PdfReader(BytesIO(pdf_bytes)).pages)
    lowered = extracted.lower()
    assert "e001" in lowered
    assert "62" in lowered
    assert "pid" not in lowered, f"PDF chứa nội dung PID lạc đề:\n{extracted}"
    assert "ứng dụng bơm" not in lowered, f"PDF chứa nội dung bơm lạc đề:\n{extracted}"
    assert "encoder" not in lowered, f"PDF chứa nội dung encoder lạc đề:\n{extracted}"
    assert "105" not in lowered, f"PDF chứa số trang 105 của encoder lạc đề:\n{extracted}"
    return extracted


def test_retriever_e001_excludes_pid_and_encoder(crm85_db):
    """Retriever chỉ trả về CC/E001 (trang 62), loại bỏ PID (trang 45) và encoder (trang 105)."""
    citations = asyncio.run(
        search_knowledge_passages(
            query=TICKET_E001_QUERY,
            db=crm85_db,
            limit=3,
        )
    )
    _assert_only_e001_citation(citations)


def test_pipeline_offline_fallback_e001_draft_citations_and_pdf(crm85_db, monkeypatch):
    """Chế độ fallback offline: draft, public citations và PDF chỉ chứa CC/E001 trang 62, Grounding >= 95%."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    pkg = asyncio.run(
        run_copilot_pipeline(
            ticket_description=TICKET_E001_QUERY,
            ticket_id=uuid.UUID("85000000-0000-0000-0000-000000000099"),
            db=crm85_db,
            api_key="",
            limit=3,
        )
    )

    assert pkg.status == "COMPLETED"
    assert pkg.grounding_score >= 0.95
    _assert_only_e001_citation(pkg.citations)

    draft_low = (pkg.draft_response or pkg.draft).lower()
    assert "e001" in draft_low
    assert "62" in draft_low
    assert "pid" not in draft_low
    assert "bơm" not in draft_low
    assert "encoder" not in draft_low

    _assert_pdf_only_e001(TICKET_E001_QUERY, pkg)


def test_pipeline_gemini_mock_e001_draft_citations_and_pdf(crm85_db):
    """Chế độ Gemini API mock: prompt lọc sạch, draft/citations/PDF chỉ chứa CC/E001 trang 62, Grounding >= 95%."""
    e001_pid = str(SD700_PASSAGES[0]["id"])
    captured_prompts = []

    async def fake_call_gemini_api(
        user_prompt: str,
        api_key: str,
        model: str = "gemini-2.5-flash",
        max_output_tokens: int = 1200,
        timeout_seconds: float = 15.0,
        system_prompt: str = "",
    ):
        captured_prompts.append((system_prompt, user_prompt))
        draft_text = (
            f"Chào quý khách, theo Hướng dẫn cài đặt biến tần SD700 (trang 62, [passage_id:{e001_pid}]), "
            "lỗi E001 quá dòng khi tăng tốc xảy ra khi tải cơ khí bị kẹt, thời gian tăng tốc quá ngắn "
            "hoặc cáp động lực chạm đất. Quý khách vui lòng kiểm tra tải cơ khí, kéo dài thời gian tăng tốc "
            "và cung cấp thêm Mã Serial (S/N) cùng dòng điện r0027. Trân trọng."
        )
        return draft_text, {"input_tokens": 180, "output_tokens": 75}

    with patch("app.services.copilot_engine.call_gemini_api", new=AsyncMock(side_effect=fake_call_gemini_api)):
        pkg = asyncio.run(
            run_copilot_pipeline(
                ticket_description=TICKET_E001_QUERY,
                ticket_id=uuid.UUID("85000000-0000-0000-0000-000000000099"),
                db=crm85_db,
                api_key="fake-gemini-key",
                limit=3,
            )
        )

    assert len(captured_prompts) == 1
    _sys_prompt, user_prompt = captured_prompts[0]
    assert "directly resolve" in SYSTEM_PROMPT_INSTRUCTIONS.lower()
    assert "trực tiếp giải quyết" in user_prompt.lower()
    assert "E001" in user_prompt
    assert "Cài đặt PID" not in user_prompt
    assert "Cài đặt encoder" not in user_prompt

    assert pkg.status == "COMPLETED"
    assert pkg.grounding_score >= 0.95
    _assert_only_e001_citation(pkg.citations)

    draft_low = (pkg.draft_response or pkg.draft).lower()
    assert "e001" in draft_low
    assert "pid" not in draft_low
    assert "encoder" not in draft_low

    _assert_pdf_only_e001(TICKET_E001_QUERY, pkg)


def test_compose_neutral_draft_and_prompt_filter_off_topic_citations_directly():
    """Defense-in-depth: _compose_neutral_draft và _build_gemini_user_prompt tự lọc trích dẫn lạc đề."""
    from app.schemas.copilot import CitationItem, IntentEnum

    cits = [
        CitationItem(
            passage_id="e001-62",
            document_title="Hướng dẫn cài đặt biến tần SD700",
            page_number=62,
            section="5.1 - CC/E001",
            content_snippet="Lỗi E001 quá dòng khi tăng tốc trên SD700.",
        ),
        CitationItem(
            passage_id="pid-45",
            document_title="Hướng dẫn cài đặt biến tần SD700",
            page_number=45,
            section="4.2 - Cài đặt PID cho ứng dụng bơm",
            content_snippet="Cài đặt thông số PID P2200=1 cho ứng dụng bơm.",
        ),
        CitationItem(
            passage_id="enc-105",
            document_title="Hướng dẫn cài đặt biến tần SD700",
            page_number=105,
            section="7.3 - Cài đặt encoder",
            content_snippet="Cài đặt encoder ABZ 1024 PPR.",
        ),
    ]

    draft = _compose_neutral_draft(
        ticket_description=TICKET_E001_QUERY,
        intent=IntentEnum.TECHNICAL_ESCALATION,
        citations=cits,
        missing_facts=["Mã Serial (S/N)"],
    )
    assert "E001" in draft
    assert "PID" not in draft
    assert "encoder" not in draft.lower()

    prompt = _build_gemini_user_prompt(
        ticket_description=TICKET_E001_QUERY,
        intent=IntentEnum.TECHNICAL_ESCALATION,
        citations=cits,
        missing_facts=["Mã Serial (S/N)"],
    )
    assert "e001-62" in prompt
    assert "pid-45" not in prompt
    assert "enc-105" not in prompt


def test_explicit_pid_or_encoder_queries_still_retrieve_their_passages(crm85_db):
    """Khi ticket thực sự hỏi về PID hoặc encoder thì vẫn truy xuất đúng đoạn tri thức đó."""
    pid_cits = asyncio.run(
        search_knowledge_passages(
            query="Hướng dẫn cài đặt thông số PID cho biến tần SD700 ứng dụng bơm",
            db=crm85_db,
            limit=3,
        )
    )
    assert any(c.page_number == 45 and "PID" in c.content_snippet for c in pid_cits)

    enc_cits = asyncio.run(
        search_knowledge_passages(
            query="Hướng dẫn cài đặt encoder ABZ cho biến tần SD700",
            db=crm85_db,
            limit=3,
        )
    )
    assert any(c.page_number == 105 and "encoder" in c.content_snippet.lower() for c in enc_cits)
