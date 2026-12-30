"""CRM-78 unit tests: Gemini API caller + fallback, Admin Exit Export (OPS 08), and Dashboard KPIs (CRM-71)."""
from __future__ import annotations

import asyncio
import io
import json
import sys
import uuid
import zipfile
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.api.deps import get_current_user
from app.main import Base, app, get_db
from app.schemas.copilot import CitationItem
from app.services import copilot_engine
from models import AuditLog, Category, CopilotPackage, KnowledgePassage, Product, Ticket


# ---------------------------------------------------------------------------
# Helpers: isolated in-memory SQLite DB fixture for Admin API tests
# ---------------------------------------------------------------------------

def _make_test_db_session_factory():
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async def _init():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    asyncio.run(_init())
    return engine, sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)


def _seed_sample_data(session_factory):
    async def _seed():
        async with session_factory() as db:
            prod = Product(id=uuid.uuid4(), code="SN-G120", name="Biến tần SN-G120")
            cat = Category(id=uuid.uuid4(), code="TECH", name="Technical")
            db.add_all([prod, cat])
            await db.flush()

            t1 = Ticket(
                id=uuid.uuid4(),
                ticket_number="SN-2026-001",
                product_id=prod.id,
                category_id=cat.id,
                subject="Lỗi F0001 quá dòng",
                description="Biến tần báo lỗi F0001 khi khởi động",
                status="OPEN",
                priority="HIGH",
                is_hazard_escalated=False,
            )
            t2 = Ticket(
                id=uuid.uuid4(),
                ticket_number="SN-2026-002",
                product_id=prod.id,
                category_id=cat.id,
                subject="Khẩn cấp có khói từ tủ điện",
                description="Tủ điện bốc khói khét",
                status="ESCALATED",
                priority="CRITICAL",
                is_hazard_escalated=True,
            )
            t3 = Ticket(
                id=uuid.uuid4(),
                ticket_number="SN-2026-003",
                product_id=prod.id,
                category_id=cat.id,
                subject="Xin tài liệu hướng dẫn",
                description="Cho xin manual SN-G120",
                status="OPEN",
                priority="LOW",
                is_hazard_escalated=False,
            )
            t4 = Ticket(
                id=uuid.uuid4(),
                ticket_number="SN-2026-004",
                product_id=prod.id,
                category_id=cat.id,
                subject="Kiểm tra bảo hành",
                description="Tra cứu tiến độ bảo hành",
                status="OPEN",
                priority="MEDIUM",
                is_hazard_escalated=False,
            )
            db.add_all([t1, t2, t3, t4])

            kp = KnowledgePassage(
                id=uuid.uuid4(),
                product_id=prod.id,
                document_name="Manual SN-G120",
                document_code="DOC-G120",
                section_name="Troubleshooting",
                section_number="4.2",
                page_number=42,
                passage_content="Kiểm tra thông số P1120 và dòng điện r0027 khi báo lỗi F0001.",
                is_approved=True,
                passage_metadata={"revision": "Rev.G", "status": "current"},
            )
            db.add(kp)

            p1 = CopilotPackage(
                id=uuid.uuid4(),
                ticket_id=t1.id,
                intent="TECHNICAL_ESCALATION",
                case_summary="Lỗi F0001",
                missing_facts=["Serial"],
                citations=[{"passage_id": str(kp.id), "document_title": "Manual SN-G120", "page_number": 42}],
                next_step="Kiểm tra P1120",
                draft="Draft 1",
                draft_response="Draft 1",
                approval_status="Approved",
                package_status="COMPLETED",
                model_version="gemini-2.5-flash",
                prompt_version="songnhat-rfp-prompt-v2.1",
                token_usage={"input_tokens": 120, "output_tokens": 45},
                latency_ms=320.5,
                grounding_score=1.0,
            )
            p2 = CopilotPackage(
                id=uuid.uuid4(),
                ticket_id=t2.id,
                intent="TECHNICAL_ESCALATION",
                case_summary="Khẩn cấp khói",
                missing_facts=[],
                citations=[],
                next_step="Ngắt điện khẩn cấp",
                draft="Draft 2",
                draft_response="Draft 2",
                approval_status="Pending",
                package_status="COMPLETED",
                model_version="songnhat-copilot-v2.1-fallback",
                prompt_version="songnhat-rfp-prompt-v2.1",
                grounding_score=1.0,
            )
            p3 = CopilotPackage(
                id=uuid.uuid4(),
                ticket_id=t3.id,
                intent="DOCUMENT_REQUEST",
                case_summary="Xin tài liệu",
                missing_facts=["Model"],
                citations=[],
                next_step="Tra cứu tài liệu",
                draft="Draft 3",
                draft_response="Draft 3",
                approval_status="Pending",
                package_status="HOLD",
                hold_reason="Token budget exceeded",
                model_version="songnhat-copilot-v2.1",
                prompt_version="songnhat-rfp-prompt-v2.1",
                grounding_score=1.0,
            )
            p4 = CopilotPackage(
                id=uuid.uuid4(),
                ticket_id=t4.id,
                intent="SERVICE_PROGRESS",
                case_summary="Tiến độ",
                missing_facts=["Phiếu"],
                citations=[],
                next_step="Tra cứu ERP",
                draft="Draft 4",
                draft_response="Draft 4",
                approval_status="Rejected",
                package_status="COMPLETED",
                model_version="gemini-2.5-flash",
                prompt_version="songnhat-rfp-prompt-v2.1",
                grounding_score=1.0,
            )
            db.add_all([p1, p2, p3, p4])

            audit = AuditLog(
                id=uuid.uuid4(),
                action="TICKET_APPROVE",
                resource_type="copilot_package",
                resource_id=str(p1.id),
                actor_email="admin@songnhat.vn",
                actor_role="ADMIN",
                status_code=200,
                details={"note": "Approved"},
            )
            db.add(audit)
            await db.commit()
    asyncio.run(_seed())


# ===========================================================================
# 1. GEMINI HTTP CALLER & SAFE FALLBACK TESTS
# ===========================================================================

def test_gemini_caller_success_with_api_key_and_token_caps(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key-123")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-2.5-flash")

    sample_citation = CitationItem(
        passage_id="P-001",
        document_title="Manual SN-G120",
        page_number=42,
        content_snippet="Kiểm tra thông số P1120 và dòng điện r0027.",
        status="current",
    )

    captured_requests = []

    class FakeResponse:
        status_code = 200
        def raise_for_status(self):
            return None
        def json(self):
            return {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": (
                                        "Chào quý khách, theo Manual SN-G120 (trang 42) [passage_id:P-001], "
                                        "vui lòng kiểm tra thông số P1120 và dòng điện r0027. Trân trọng."
                                    )
                                }
                            ]
                        }
                    }
                ],
                "usageMetadata": {"promptTokenCount": 150, "candidatesTokenCount": 35},
            }

    class FakeAsyncClient:
        def __init__(self, timeout=None):
            self.timeout = timeout
        async def __aenter__(self):
            return self
        async def __aexit__(self, exc_type, exc, tb):
            return False
        async def post(self, url, params=None, json=None):
            captured_requests.append({"url": url, "params": params, "json": json, "timeout": self.timeout})
            return FakeResponse()

    async def fake_search(*args, **kwargs):
        return [sample_citation]

    with patch.object(copilot_engine.httpx, "AsyncClient", FakeAsyncClient), \
         patch.object(copilot_engine, "search_knowledge_passages", side_effect=fake_search):
        pkg = asyncio.run(
            copilot_engine.run_copilot_pipeline(
                ticket_description="Biến tần SN-G120 báo lỗi F0001",
                db=None,
            )
        )

    assert len(captured_requests) == 1
    req = captured_requests[0]
    assert "generativelanguage.googleapis.com" in req["url"]
    assert "gemini-2.5-flash:generateContent" in req["url"]
    assert req["params"]["key"] == "test-gemini-key-123"
    assert req["json"]["generationConfig"]["maxOutputTokens"] <= 1200
    assert req["timeout"] == 15.0

    assert pkg.status == "COMPLETED"
    assert pkg.model_version == "gemini-2.5-flash"
    assert pkg.grounding_score >= 0.95
    assert len(pkg.draft.split()) < 180
    assert "[passage_id:P-001]" in pkg.draft


def test_gemini_caller_enforces_8k_input_token_cap():
    huge_prompt = "token " * 8500
    with pytest.raises(ValueError, match="8000"):
        asyncio.run(
            copilot_engine.call_gemini_api(
                user_prompt=huge_prompt,
                api_key="test-key",
            )
        )


def test_gemini_fallback_when_api_key_missing(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(copilot_engine.settings, "gemini_api_key", None)

    sample_citation = CitationItem(
        passage_id="P-002",
        document_title="Manual SN-G120",
        page_number=10,
        content_snippet="Kiểm tra cầu chì nguồn đầu vào.",
        status="current",
    )

    async def fake_search(*args, **kwargs):
        return [sample_citation]

    with patch.object(copilot_engine, "search_knowledge_passages", side_effect=fake_search):
        pkg = asyncio.run(
            copilot_engine.run_copilot_pipeline(
                ticket_description="Biến tần không lên nguồn",
                db=None,
            )
        )

    assert pkg.status == "COMPLETED"
    assert "fallback" in pkg.model_version.lower()
    assert pkg.grounding_score >= 0.95
    assert len(pkg.draft.split()) < 180


@pytest.mark.parametrize("error_mode", ["http_429", "http_500", "timeout", "network_error", "low_grounding"])
def test_gemini_fallback_on_errors_timeout_and_low_grounding(monkeypatch, error_mode):
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key-123")

    sample_citation = CitationItem(
        passage_id="P-003",
        document_title="Manual SN-G120",
        page_number=15,
        content_snippet="Kiểm tra điện áp DC bus.",
        status="current",
    )

    class FakeAsyncClient:
        def __init__(self, timeout=None):
            self.timeout = timeout
        async def __aenter__(self):
            return self
        async def __aexit__(self, exc_type, exc, tb):
            return False
        async def post(self, url, params=None, json=None):
            if error_mode == "timeout":
                raise httpx.ReadTimeout("Timed out")
            if error_mode == "network_error":
                raise httpx.ConnectError("Offline")
            if error_mode in {"http_429", "http_500"}:
                code = 429 if error_mode == "http_429" else 500
                req = httpx.Request("POST", url)
                resp = httpx.Response(code, request=req)
                raise httpx.HTTPStatusError("Error", request=req, response=resp)

            class LowGroundingResp:
                def raise_for_status(self):
                    return None
                def json(self):
                    return {
                        "candidates": [
                            {
                                "content": {
                                    "parts": [
                                        {
                                            "text": (
                                                "Theo tài liệu bịa đặt [passage_id:FAKE-999], "
                                                "hãy thay toàn bộ bo mạch công suất ngay lập tức."
                                            )
                                        }
                                    ]
                                }
                            }
                        ]
                    }
            return LowGroundingResp()

    async def fake_search(*args, **kwargs):
        return [sample_citation]

    with patch.object(copilot_engine.httpx, "AsyncClient", FakeAsyncClient), \
         patch.object(copilot_engine, "search_knowledge_passages", side_effect=fake_search):
        pkg = asyncio.run(
            copilot_engine.run_copilot_pipeline(
                ticket_description="Lỗi điện áp DC bus thấp",
                db=None,
            )
        )

    if error_mode == "timeout":
        assert pkg.status == "HOLD"
        assert pkg.hold_reason_code == "PROVIDER_TIMEOUT"
        assert pkg.manual_fallback
    elif error_mode in {"http_429", "http_500", "network_error"}:
        assert pkg.status == "HOLD"
        assert pkg.hold_reason_code == "PROVIDER_UNAVAILABLE"
        assert pkg.manual_fallback
    else:
        assert pkg.status == "COMPLETED"
        assert "fallback" in pkg.model_version.lower()
        assert pkg.grounding_score >= 0.95
        assert "FAKE-999" not in pkg.draft


# ===========================================================================
# 2. ADMIN EXIT EXPORT (OPS 08) & DASHBOARD KPIs (CRM-71) TESTS
# ===========================================================================

@pytest.fixture()
def admin_client():
    engine, session_factory = _make_test_db_session_factory()
    _seed_sample_data(session_factory)

    async def override_get_db():
        async with session_factory() as session:
            yield session

    current_user_state = {"email": "admin@songnhat.vn", "role": "administrator"}
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = lambda: current_user_state

    client = TestClient(app)
    yield client, current_user_state, session_factory

    app.dependency_overrides.clear()
    asyncio.run(engine.dispose())


@pytest.mark.parametrize("role", ["support_agent", "technical_approver", "knowledge_steward", "STAFF", "ENGINEER", "MANAGER"])
def test_exit_export_and_kpis_reject_non_admin_with_403(admin_client, role):
    client, user_state, _ = admin_client
    user_state["role"] = role

    res_zip = client.get("/api/v1/admin/exit-export")
    assert res_zip.status_code == 403

    res_json = client.get("/api/v1/admin/exit-export?format=json")
    assert res_json.status_code == 403

    res_kpi = client.get("/api/v1/admin/dashboard/kpis")
    assert res_kpi.status_code == 403


def test_exit_export_zip_contains_manifest_and_5_datasets(admin_client):
    client, user_state, _ = admin_client
    user_state["role"] = "ADMIN"

    res = client.get("/api/v1/admin/exit-export")
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("application/zip")

    with zipfile.ZipFile(io.BytesIO(res.content), "r") as zf:
        names = set(zf.namelist())
        expected_files = {
            "manifest.json",
            "cases.json",
            "knowledge_references.json",
            "mappings.json",
            "versions.json",
            "audit_logs.json",
        }
        assert expected_files <= names

        manifest = json.loads(zf.read("manifest.json"))
        assert manifest["standard"] == "SongNhat-OPS-08"
        assert manifest["counts"]["cases"] == 4
        assert manifest["counts"]["knowledge_references"] == 1
        assert manifest["counts"]["mappings"] == 4

        cases = json.loads(zf.read("cases.json"))
        assert len(cases) == 4
        assert any(c["ticket_number"] == "SN-2026-001" for c in cases)

        k_refs = json.loads(zf.read("knowledge_references.json"))
        assert len(k_refs) == 1
        assert k_refs[0]["revision"] == "Rev.G"
        assert k_refs[0]["status"] == "current"

        mappings = json.loads(zf.read("mappings.json"))
        assert len(mappings) == 4

        versions = json.loads(zf.read("versions.json"))
        assert versions["rfp_standard"] == "SongNhat-OPS-08"
        assert "gemini-2.5-flash" in versions["package_model_versions"]

        audits = json.loads(zf.read("audit_logs.json"))
        assert len(audits) == 5  # 1 AuditLog + 4 CopilotPackage telemetry records


def test_exit_export_json_format(admin_client):
    client, user_state, _ = admin_client
    user_state["role"] = "administrator"

    res = client.get("/api/v1/admin/exit-export?format=json")
    assert res.status_code == 200
    data = res.json()

    assert "exported_at" in data
    assert data["standard"] == "SongNhat-OPS-08"
    for key in ("cases", "knowledge_references", "mappings", "versions", "audit_logs"):
        assert key in data
    assert len(data["cases"]) == 4
    assert len(data["knowledge_references"]) == 1
    assert len(data["mappings"]) == 4


def test_dashboard_kpis_with_real_data(admin_client):
    client, user_state, _ = admin_client
    user_state["role"] = "ADMIN"

    res = client.get("/api/v1/admin/dashboard/kpis")
    assert res.status_code == 200
    data = res.json()

    # 4 packages: p1 (Approved/COMPLETED), p2 (Pending/COMPLETED), p3 (HOLD), p4 (Rejected/COMPLETED)
    # useful = p1, p2 => 2 / 4 = 50.0%
    # escalated = p1 (TECHNICAL_ESCALATION), p2 (TECHNICAL_ESCALATION + hazard) => 2 / 4 = 50.0%
    assert data["total_tickets"] == 4
    assert data["total_packages"] == 4
    assert data["useful_packages"] == 2
    assert data["escalated_packages"] == 2
    assert data["useful_assistance_rate"] == 50.0
    assert data["escalation_rate"] == 50.0


def test_dashboard_kpis_empty_db_returns_zero_rates():
    engine, session_factory = _make_test_db_session_factory()

    async def override_get_db():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = lambda: {"email": "admin@songnhat.vn", "role": "ADMIN"}

    try:
        client = TestClient(app)
        res = client.get("/api/v1/admin/dashboard/kpis")
        assert res.status_code == 200
        data = res.json()
        assert data == {
            "useful_assistance_rate": 0.0,
            "escalation_rate": 0.0,
            "total_packages": 0,
            "useful_packages": 0,
            "escalated_packages": 0,
            "total_tickets": 0,
        }
    finally:
        app.dependency_overrides.clear()
        asyncio.run(engine.dispose())
