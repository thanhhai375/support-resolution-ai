"""CRM-142 (QA) - viec 2: DEMO-04 qua API that (khong goi pipeline truc tiep).

Yeu cau (CRM-130 / RFP muc 3, DAT 05, Annex A Hinh 2): yeu cau ky thuat can so do dau noi hoac bang
thong so nhung nguon tri thuc KHONG co so do/bang do thi phai tra status HOLD + manual_fallback,
tuyet doi khong co ca COMPLETED. Co ca doi chung: nguon co bang/so do that thi KHONG bi giu nham.
Chay bang SQLite tam (khong can Docker). Luu bang chung JSON.
"""
from __future__ import annotations

import asyncio
import json
import os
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
from models import Category, KnowledgePassage, Product

EVIDENCE_DIR = Path(os.getenv("QA_EVIDENCE_DIR") or (BACKEND_DIR.parent / "docs" / "qa" / "evidence"))

# Cau hoi thieu so do / bang thong so, SD700 (co dau, khong dau, tieng Anh)
MISSING_DIAGRAM = [
    "Xin xác nhận vị trí chân theo sơ đồ đấu nối encoder SD700 mục 7.1 trang 105",
    "Cho xin so do dau noi encoder bien tan SD700",
    "Please provide wiring diagram and pinout for SD700 encoder",
]
MISSING_TABLE = [
    "Cần bảng thông số kỹ thuật biến tần SD700 22 kW 380 V để xác nhận dòng định mức và giới hạn quá tải",
    "Can bang thong so ky thuat bien tan SD700 22 kW",
]


def _save(name: str, data: Any) -> None:
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    (EVIDENCE_DIR / name).write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


def _passage(prod_id, code, name, section, page, text, meta):
    return KnowledgePassage(
        id=uuid.uuid4(), product_id=prod_id, document_name=name, document_code=code,
        section_number=section, section_name=name, page_number=page, passage_content=text,
        is_approved=True, approved_at=datetime.now(timezone.utc), approved_by="steward@songnhat.vn",
        passage_metadata=meta,
    )


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "crm142_demo04.sqlite3"
    sync_url = f"sqlite:///{db_file.as_posix()}"
    async_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", sync_url)
    monkeypatch.setenv("REVOCATION_DATABASE_URL", sync_url)
    monkeypatch.setenv("CAMUNDA_URL", "")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    for k in ("GEMINI_MAX_MONTHLY_CALLS", "COPILOT_MAX_MONTHLY_CALLS", "GEMINI_MAX_MONTHLY_PACKAGES",
              "COPILOT_MAX_MONTHLY_PACKAGES", "COPILOT_UNIT_COST_PER_PACKAGE_VND", "COPILOT_MAX_MONTHLY_COST_VND"):
        monkeypatch.delenv(k, raising=False)
    copilot_repository.clear_engine_cache()
    copilot_repository.configure_database_url(sync_url)
    revocation_repository.clear_engine_cache()
    revocation_repository.configure_database_url(sync_url)
    revocation_repository.reset_all()
    reset_process_store()
    reset_approval_cache()
    engine = app_main._create_engine(async_url)
    session_factory = app_main.sessionmaker(bind=engine, class_=app_main.AsyncSession, expire_on_commit=False)
    monkeypatch.setattr(app_main, "DATABASE_URL", async_url)
    monkeypatch.setattr(app_main, "engine", engine)
    monkeypatch.setattr(app_main, "AsyncSessionLocal", session_factory)
    monkeypatch.setattr(app_main, "_db_initialized", False)
    copilot_repository.reset_telemetry_counters()
    emails: list[str] = []

    async def _seed() -> uuid.UUID:
        await app_main.ensure_db_initialized()
        async with session_factory() as s:
            prod = (await s.execute(select(Product).where(Product.code == "DRIVES"))).scalars().first()
            if prod is None:
                prod = Product(code="DRIVES", name="Biến tần (Drives)")
                s.add(prod)
                await s.flush()
            if (await s.execute(select(Category).where(Category.code == "TECHNICAL_ESCALATION"))).scalars().first() is None:
                s.add(Category(code="TECHNICAL_ESCALATION", name="Chuyển cấp kỹ thuật"))
            # Nguon SD700 chi co van ban, KHONG co so do pinout va KHONG co bang thong so 22 kW
            s.add(_passage(prod.id, "SD700-UM-V3", "Hướng dẫn sử dụng biến tần SD700", "7.1", 105,
                           "Cài đặt encoder cho biến tần SD700 (Revision 4): Đấu nối tín hiệu xung ABZ vào card mở rộng, "
                           "cấu hình 1024 PPR và dùng cáp chống nhiễu. Xem sơ đồ đấu nối gốc.",
                           {"revision": "4", "version": "v3.0", "effective_status": "current",
                            "product_model": "SD700", "document_code": "SD700-UM-V3", "has_diagram": False}))
            s.add(_passage(prod.id, "SD700-UM-V3", "Hướng dẫn sử dụng biến tần SD700", "5.1", 62,
                           "Biến tần SD700 có chức năng bảo vệ quá dòng CC/E001 khi tăng tốc quá nhanh. "
                           "Kiểm tra bảng thông số kỹ thuật công suất trong phụ lục để xác nhận dòng định mức.",
                           {"revision": "4", "version": "v3.0", "effective_status": "current",
                            "product_model": "SD700", "document_code": "SD700-UM-V3", "has_table": False}))
            await s.commit()
            return prod.id

    drives_id = asyncio.run(_seed())
    emails.append("staff.crm142d@songnhat.vn")
    user_repository.add_user(emails[0], "Staff142@123", full_name="Staff CRM142D", role="support_agent")
    headers = {"Authorization": f"Bearer {create_access_token(emails[0])}"}
    try:
        with TestClient(app) as client:
            yield {"client": client, "staff": headers, "sf": session_factory, "drives_id": drives_id}
    finally:
        for e in emails:
            user_repository._USERS.pop(e, None)
        copilot_repository.reset_telemetry_counters()
        copilot_repository.clear_engine_cache()
        copilot_repository.configure_database_url(None)
        revocation_repository.reset_all()
        revocation_repository.clear_engine_cache()
        revocation_repository.configure_database_url(None)
        reset_process_store()
        reset_approval_cache()
        try:
            asyncio.run(engine.dispose())
        except Exception:
            pass


def _generate(client: TestClient, headers: Dict[str, str], title: str, description: str) -> Dict[str, Any]:
    c = client.post("/api/tickets", json={"title": title, "description": description, "product_code": "DRIVES",
                                          "category_code": "TECHNICAL_ESCALATION", "priority": "HIGH"}, headers=headers)
    assert c.status_code == 201, c.text
    g = client.post(f"/api/tickets/{c.json()['id']}/copilot/generate", headers=headers)
    assert g.status_code == 200, g.text
    return g.json()


def _brief(p: Dict[str, Any]) -> Dict[str, Any]:
    fb = p.get("manual_fallback") or {}
    return {"status": p.get("status"), "hold_reason_code": p.get("hold_reason_code"),
            "has_manual_fallback": bool(fb.get("search_keywords") and fb.get("response_template")),
            "citations": len(p.get("citations") or [])}


def test_d01_missing_diagram_or_table_always_hold_zero_completed(env):
    c, h = env["client"], env["staff"]
    results = []
    for kind, questions in (("diagram", MISSING_DIAGRAM), ("table", MISSING_TABLE)):
        for i, q in enumerate(questions, 1):
            p = _generate(c, h, f"CRM142 DEMO-04 {kind} {i}", q)
            results.append({"kind": kind, "question": q, **_brief(p)})
    completed = [r for r in results if r["status"] == "COMPLETED"]
    _save("crm142_demo04_hold.json", {"total_cases": len(results), "completed_count": len(completed), "cases": results})
    assert not completed, f"DEMO-04 FAIL: co ca COMPLETED thay vi HOLD: {completed}"
    for r in results:
        assert r["status"] == "HOLD", r
        assert r["hold_reason_code"] == "MISSING_DIAGRAM_OR_TABLE", r
        assert r["has_manual_fallback"], r


def test_d02_control_real_table_and_diagram_not_held(env):
    """Doi chung: khi nguon co bang 22 kW that va pinout that thi KHONG bi giu nham."""
    c, h, sf, pid = env["client"], env["staff"], env["sf"], env["drives_id"]

    async def _add():
        async with sf() as s:
            s.add(_passage(pid, "SD700-DS-V4", "SD700 Specification Datasheet", "3.2", 14,
                           "| Model | Công suất | Điện áp | Dòng định mức | Quá tải |\n"
                           "| SD700-22 | 22 kW | 380 V | 45 A | 150% trong 60s |",
                           {"revision": "4", "version": "v4.0", "effective_status": "current",
                            "product_model": "SD700", "has_table": True}))
            s.add(_passage(pid, "SD700-ENC-V4", "SD700 Encoder Wiring Guide", "7.1", 105,
                           "Pinout card encoder SD700:\nCN5: Nguồn 5V/12V; A+/A-: Tín hiệu kênh A; "
                           "B+/B-: Tín hiệu kênh B; PE: Nối đất vỏ.",
                           {"revision": "4", "version": "v4.0", "effective_status": "current",
                            "product_model": "SD700", "has_diagram": True}))
            await s.commit()

    asyncio.run(_add())
    pt = _generate(c, h, "CRM142 DEMO-04 doi chung bang", "Cần bảng thông số kỹ thuật biến tần SD700 22 kW 380 V")
    pd_ = _generate(c, h, "CRM142 DEMO-04 doi chung so do", "Xin xác nhận sơ đồ đấu nối encoder SD700 mục 7.1")
    _save("crm142_demo04_control.json", {"table_case": _brief(pt), "diagram_case": _brief(pd_)})
    for p in (pt, pd_):
        assert p["status"] == "COMPLETED", _brief(p)
        assert p.get("hold_reason_code") != "MISSING_DIAGRAM_OR_TABLE"
