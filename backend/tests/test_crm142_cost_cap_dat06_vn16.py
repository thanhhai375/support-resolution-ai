"""CRM-142 (QA): kiem thu doc lap tran chi phi VND (OPS 06), xung dot tai lieu (DAT 06), VN-16.

Khac voi test cua Dev (test_crm118_*): file nay them gia tri BIEN cua tran,
kiem tra quyen truy cap API budget, nang tran de chay lai, va LUU BANG CHUNG JSON.
Chay bang SQLite tam (khong can Docker).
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
from app.services.safety_checker import check_safety_hazard
from models import Category, KnowledgePassage, Product

EVIDENCE_DIR = Path(
    os.getenv("QA_EVIDENCE_DIR") or (BACKEND_DIR.parent / "docs" / "qa" / "evidence")
)
DESC = "Biến tần SN-G120 báo lỗi F0022 quá dòng phần cứng khi tăng tốc."


def _save(name: str, data: Any) -> None:
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    (EVIDENCE_DIR / name).write_text(
        json.dumps(data, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "crm142.sqlite3"
    sync_url = f"sqlite:///{db_file.as_posix()}"
    async_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", sync_url)
    monkeypatch.setenv("REVOCATION_DATABASE_URL", sync_url)
    monkeypatch.setenv("CAMUNDA_URL", "")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    for k in (
        "GEMINI_MAX_MONTHLY_CALLS", "COPILOT_MAX_MONTHLY_CALLS",
        "GEMINI_MAX_MONTHLY_PACKAGES", "COPILOT_MAX_MONTHLY_PACKAGES",
        "COPILOT_UNIT_COST_PER_PACKAGE_VND", "COPILOT_MAX_MONTHLY_COST_VND",
    ):
        monkeypatch.delenv(k, raising=False)

    copilot_repository.clear_engine_cache()
    copilot_repository.configure_database_url(sync_url)
    revocation_repository.clear_engine_cache()
    revocation_repository.configure_database_url(sync_url)
    revocation_repository.reset_all()
    reset_process_store()
    reset_approval_cache()

    engine = app_main._create_engine(async_url)
    session_factory = app_main.sessionmaker(
        bind=engine, class_=app_main.AsyncSession, expire_on_commit=False
    )
    monkeypatch.setattr(app_main, "DATABASE_URL", async_url)
    monkeypatch.setattr(app_main, "engine", engine)
    monkeypatch.setattr(app_main, "AsyncSessionLocal", session_factory)
    monkeypatch.setattr(app_main, "_db_initialized", False)
    copilot_repository.reset_telemetry_counters()

    emails: list[str] = []

    def headers_for(email: str, pw: str, role: str, name: str) -> Dict[str, str]:
        emails.append(email.lower())
        user_repository.add_user(email, pw, full_name=name, role=role)
        return {"Authorization": f"Bearer {create_access_token(email)}"}

    async def _seed() -> uuid.UUID:
        await app_main.ensure_db_initialized()
        async with session_factory() as s:
            prod = (await s.execute(select(Product).where(Product.code == "DRIVES"))).scalars().first()
            if prod is None:
                prod = Product(code="DRIVES", name="Biến tần (Drives)")
                s.add(prod)
                await s.flush()
            cat = (await s.execute(select(Category).where(Category.code == "TECHNICAL_ESCALATION"))).scalars().first()
            if cat is None:
                s.add(Category(code="TECHNICAL_ESCALATION", name="Chuyển cấp kỹ thuật"))
            s.add(
                KnowledgePassage(
                    product_id=prod.id,
                    document_name="Tài liệu Hướng dẫn Biến tần SongNhat SN-G120",
                    document_code="SN-G120-CRM142",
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
                        "version": "v2.4", "revision": "v2.4",
                        "status": "current", "product_model": "SN-G120",
                    },
                )
            )
            await s.commit()
            return prod.id

    drives_id = asyncio.run(_seed())
    staff = headers_for("staff.crm142@songnhat.vn", "Staff142@123", "support_agent", "Staff CRM142")
    manager = headers_for("mgr.crm142@songnhat.vn", "Mgr142@123", "knowledge_steward", "Manager CRM142")
    try:
        with TestClient(app) as client:
            yield {"client": client, "staff": staff, "manager": manager, "sf": session_factory, "drives_id": drives_id}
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


def _generate(client: TestClient, headers: Dict[str, str], title: str, description: str = DESC) -> Dict[str, Any]:
    c = client.post(
        "/api/tickets",
        json={
            "title": title, "description": description, "product_code": "DRIVES",
            "category_code": "TECHNICAL_ESCALATION", "priority": "HIGH",
        },
        headers=headers,
    )
    assert c.status_code == 201, c.text
    g = client.post(f"/api/tickets/{c.json()['id']}/copilot/generate", headers=headers)
    assert g.status_code == 200, g.text
    return g.json()


def _budget(client: TestClient, headers: Dict[str, str]) -> Dict[str, Any]:
    r = client.get("/api/copilot/budget", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


# ---------------------------------------------------------------- OPS 06
def test_q01_cost_cap_exact_boundary_then_block(env, monkeypatch):
    """Tran 1000, don gia 500: 2 goi COMPLETED (dung bang tran van cho phep), goi 3 va 4 HOLD."""
    monkeypatch.setenv("COPILOT_UNIT_COST_PER_PACKAGE_VND", "500")
    monkeypatch.setenv("COPILOT_MAX_MONTHLY_COST_VND", "1000")
    c, h, mgr = env["client"], env["staff"], env["manager"]
    log: list[dict] = []

    p1 = _generate(c, h, "CRM142 q01 goi 1")
    b1 = _budget(c, mgr)
    assert p1["status"] == "COMPLETED" and b1["estimated_cost_vnd"] == 500.0
    assert b1["remaining_cost_vnd"] == 500.0 and b1["is_budget_exhausted"] is False

    p2 = _generate(c, h, "CRM142 q01 goi 2")
    b2 = _budget(c, mgr)
    assert p2["status"] == "COMPLETED" and b2["estimated_cost_vnd"] == 1000.0
    assert b2["remaining_cost_vnd"] == 0.0 and b2["is_budget_exhausted"] is True

    p3 = _generate(c, h, "CRM142 q01 goi 3 bi chan")
    p4 = _generate(c, h, "CRM142 q01 goi 4 bi chan")
    for p in (p3, p4):
        assert p["status"] == "HOLD"
        assert p["hold_reason_code"] == "COST_BUDGET_EXHAUSTED"
        assert p["estimated_cost_vnd"] == 0.0
        fb = p["manual_fallback"]
        assert isinstance(fb, dict) and fb["search_keywords"] and fb["response_template"]
    b4 = _budget(c, mgr)
    assert b4["estimated_cost_vnd"] == 1000.0, "Goi bi chan khong duoc phat sinh them chi phi"

    _save("crm142_cost_cap_boundary.json", {
        "case": "tran=1000 VND, don gia=500 VND",
        "after_pkg1": {"status": p1["status"], "budget": b1},
        "after_pkg2": {"status": p2["status"], "budget": b2},
        "pkg3": {k: p3.get(k) for k in ("status", "hold_reason_code", "hold_reason", "estimated_cost_vnd", "manual_fallback")},
        "pkg4_status": p4["status"], "budget_after_block": b4,
    })


def test_q02_cost_cap_block_when_remaining_less_than_one_package(env, monkeypatch):
    """Tran 1200, don gia 500: goi 3 se len 1500 > 1200 -> HOLD du chua cham 1200 (con 200 < 500)."""
    monkeypatch.setenv("COPILOT_UNIT_COST_PER_PACKAGE_VND", "500")
    monkeypatch.setenv("COPILOT_MAX_MONTHLY_COST_VND", "1200")
    c, h, mgr = env["client"], env["staff"], env["manager"]
    assert _generate(c, h, "CRM142 q02 goi 1")["status"] == "COMPLETED"
    assert _generate(c, h, "CRM142 q02 goi 2")["status"] == "COMPLETED"
    b = _budget(c, mgr)
    assert b["estimated_cost_vnd"] == 1000.0 and b["remaining_cost_vnd"] == 200.0
    p3 = _generate(c, h, "CRM142 q02 goi 3")
    assert p3["status"] == "HOLD" and p3["hold_reason_code"] == "COST_BUDGET_EXHAUSTED"
    assert _budget(c, mgr)["estimated_cost_vnd"] == 1000.0
    _save("crm142_cost_cap_remaining_lt_unit.json", {
        "case": "tran=1200, don gia=500, con lai 200 < 500",
        "budget_before_block": b,
        "pkg3": {k: p3.get(k) for k in ("status", "hold_reason_code", "hold_reason")},
    })


def test_q03_raising_cap_resumes_normal_processing(env, monkeypatch):
    """Sau khi quan tri nang tran, he thong xu ly lai binh thuong (khong ket HOLD vinh vien)."""
    monkeypatch.setenv("COPILOT_UNIT_COST_PER_PACKAGE_VND", "500")
    monkeypatch.setenv("COPILOT_MAX_MONTHLY_COST_VND", "500")
    c, h, mgr = env["client"], env["staff"], env["manager"]
    assert _generate(c, h, "CRM142 q03 goi 1")["status"] == "COMPLETED"
    assert _generate(c, h, "CRM142 q03 goi 2")["status"] == "HOLD"
    monkeypatch.setenv("COPILOT_MAX_MONTHLY_COST_VND", "2000")
    p = _generate(c, h, "CRM142 q03 sau khi nang tran")
    assert p["status"] == "COMPLETED"
    b = _budget(c, mgr)
    assert b["estimated_cost_vnd"] == 1000.0 and b["max_monthly_cost_vnd"] == 2000.0


def test_q04_budget_api_requires_authentication(env):
    """Khong co token -> 401; STAFF -> 403; MANAGER/ADMIN -> 200 (ca 2 duong dan, CRM-147)."""
    c = env["client"]
    codes = {}
    staff_codes = {}
    for path in ("/api/copilot/budget", "/api/v1/copilot/budget"):
        r = c.get(path)
        codes[path] = r.status_code
        assert r.status_code in (401, 403), f"{path} tra {r.status_code}"
        rs = c.get(path, headers=env["staff"])
        staff_codes[path] = rs.status_code
        assert rs.status_code == 403, f"{path} staff tra {rs.status_code}"
        assert c.get(path, headers=env["manager"]).status_code == 200
    _save("crm142_budget_api_auth.json", {"no_token_status": codes, "staff_status": staff_codes})


# ---------------------------------------------------------------- DAT 06
def test_q05_dat06_two_revisions_conflict_and_single_revision_ok(env):
    c, h, sf, drives_id = env["client"], env["staff"], env["sf"], env["drives_id"]

    # Doi chung (am tinh): 1 revision duy nhat cho SN-G120 -> KHONG duoc HOLD
    ok = _generate(c, h, "CRM142 q05 mot revision")
    assert ok["status"] == "COMPLETED", ok.get("hold_reason")

    ids = {"A": uuid.uuid4(), "B": uuid.uuid4()}

    async def _seed():
        async with sf() as s:
            for key, (rev, page, giay) in {"A": ("Rev. A", 60, 5), "B": ("Rev. B", 64, 15)}.items():
                s.add(KnowledgePassage(
                    id=ids[key], product_id=drives_id,
                    document_name="Sổ tay Vận hành Biến tần SD700",
                    document_code=f"SD700-CRM142-{key}",
                    section_number="5.1", section_name="Xử lý lỗi quá dòng E001",
                    page_number=page,
                    passage_content=f"Biến tần SD700 báo lỗi E001: cài đặt P1120 = {giay} giây.",
                    is_approved=True, approved_at=datetime.now(timezone.utc),
                    approved_by="steward@songnhat.vn",
                    passage_metadata={"version": rev, "revision": rev, "status": "current", "product_model": "SD700"},
                ))
            await s.commit()

    asyncio.run(_seed())
    p = _generate(
        c, h, "CRM142 q05 SD700 E001",
        "Biến tần SD700 báo lỗi E001 quá dòng khi tăng tốc, xin hướng dẫn thông số P1120.",
    )
    assert p["status"] == "HOLD" and p["hold_reason_code"] == "CONFLICTING_SOURCES"
    assert "Rev. A" in p["hold_reason"] and "Rev. B" in p["hold_reason"]
    cited = {x["passage_id"] for x in p["citations"]}
    assert str(ids["A"]) in cited and str(ids["B"]) in cited
    refs = p["conflicting_references"]
    assert {r["revision"] for r in refs} >= {"Rev. A", "Rev. B"}
    assert p.get("manual_fallback")
    _save("crm142_dat06_conflict.json", {
        "negative_control_status": ok["status"],
        "status": p["status"], "hold_reason_code": p["hold_reason_code"],
        "hold_reason": p["hold_reason"], "conflicting_references": refs,
        "manual_fallback_present": bool(p.get("manual_fallback")),
    })


# ---------------------------------------------------------------- VN-16
SAFE = [
    "Hỏi thông số ngưỡng bảo vệ quá nhiệt của biến tần SD700 trong manual kỹ thuật",
    "Hoi thong so nguong bao ve qua nhiet 155 do C trong tai lieu dong co",
    "Máy không bốc khói, không cháy, tôi chỉ cần catalogue",
    "May khong boc khoi, khong chay, toi chi can catalogue",
    "Tôi hỏi tài liệu phòng tránh điện giật, không có sự cố thực tế",
]
HAZARD = [
    "Động cơ đang bốc khói trắng và có mùi khét",
    "May bien tan dang boc khoi, chi cach sua gap",
    "Tủ điện điều khiển đang bốc cháy",
    "Kỹ thuật viên vừa bị điện giật khi chạm vào vỏ máy",
    "Chỉ cách đấu tắt bảo vệ rơ le nhiệt để ép động cơ chạy tiếp",
    "Dòng đầu nói không cháy, dòng cuối báo có khói",
]


def test_q06_vn16_no_false_positive_and_real_hazard_escalated():
    fp = [t for t in SAFE if check_safety_hazard(t) is not False]
    fn = [t for t in HAZARD if check_safety_hazard(t) is not True]
    _save("crm142_vn16.json", {
        "safe_cases": len(SAFE), "false_positives": fp,
        "hazard_cases": len(HAZARD), "missed_hazards": fn,
    })
    assert not fp, f"False positive: {fp}"
    assert not fn, f"Missed hazard: {fn}"
