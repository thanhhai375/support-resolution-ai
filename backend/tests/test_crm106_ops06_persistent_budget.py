"""CRM-106 / OPS 06: Persistent DB Monthly Call/Package Budget & Real API Metering Tests.

Runs locally against the real FastAPI `app` (`TestClient(app)`) backed by a temporary
file-based SQLite database (no Docker required) to verify:
1. B03: Real `POST /api/tickets/{id}/copilot/generate` calls (without `model_caller`)
   are atomically metered in `ai_usage_meters` and blocked with `HOLD` + `BUDGET_EXHAUSTED`
   + `manual_fallback` once `GEMINI_MAX_MONTHLY_CALLS` is reached.
2. B04: Monthly call/package counters and per-package 2-call counters survive a full
   simulated Backend process restart (clearing all in-memory state, disposing engines,
   and opening a fresh `TestClient` against the same DB file).
3. Monthly `800 packages/month` cap (tested via `GEMINI_MAX_MONTHLY_PACKAGES=2`),
   accurate `SUCCESS` / `FAILED` / `HOLD_BLOCKED` status breakdowns, reconciliation with
   `copilot_packages`, and idempotent non-destructive Migration 009 SQL.
"""
from __future__ import annotations

import asyncio
import importlib
import re
import sys
from pathlib import Path
from typing import Any, Callable, Dict
from unittest.mock import AsyncMock, patch

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import pytest
from fastapi.testclient import TestClient

import app.main as app_main
from app.api.v1.camunda_workflow import reset_approval_cache
from app.camunda.worker import reset_process_store
from app.core.security import create_access_token
from app.main import app
from app.repositories import copilot_repository, revocation_repository, user_repository
from models import AIPackageUsageMeter, AIUsageMeter

MIGRATION_009 = BACKEND_DIR / "migrations" / "009_add_ai_usage_meters.sql"
INITIAL_SCHEMA = BACKEND_DIR / "migrations" / "001_initial_schema.sql"
TICKET_DESC = "Biến tần SD700 báo lỗi E001 quá dòng khi tăng tốc"


@pytest.fixture
def crm106_sqlite_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Provide a factory that boots a fresh TestClient + SQLite engine on a shared temp DB file."""
    db_file = tmp_path / "crm106_persistent_budget.sqlite3"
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

    copilot_repository.clear_engine_cache()
    copilot_repository.configure_database_url(sqlite_sync_url)
    revocation_repository.clear_engine_cache()
    revocation_repository.configure_database_url(sqlite_sync_url)
    revocation_repository.reset_all()
    reset_process_store()
    reset_approval_cache()

    created_emails: list[str] = []
    active_engines: list[Any] = []

    def register_headers(email: str, password: str, role: str, full_name: str) -> dict[str, str]:
        if email.lower() not in created_emails:
            created_emails.append(email.lower())
        user_repository.add_user(email, password, full_name=full_name, role=role)
        token = create_access_token(email)
        return {"Authorization": f"Bearer {token}"}

    def bind_new_app_engine() -> Any:
        eng = app_main._create_engine(sqlite_async_url)
        sess_local = app_main.sessionmaker(
            bind=eng, class_=app_main.AsyncSession, expire_on_commit=False
        )
        monkeypatch.setattr(app_main, "DATABASE_URL", sqlite_async_url)
        monkeypatch.setattr(app_main, "engine", eng)
        monkeypatch.setattr(app_main, "AsyncSessionLocal", sess_local)
        monkeypatch.setattr(app_main, "_db_initialized", False)
        active_engines.append(eng)
        return eng

    bind_new_app_engine()
    copilot_repository.reset_telemetry_counters()

    staff_headers = register_headers(
        "staff.crm106@songnhat.vn", "Staff106@123", "support_agent", "Staff CRM106"
    )
    engineer_headers = register_headers(
        "eng.crm106@songnhat.vn", "Eng106@123", "technical_approver", "Engineer CRM106"
    )
    manager_headers = register_headers(
        "mgr.crm106@songnhat.vn", "Mgr106@123", "knowledge_steward", "Manager CRM106"
    )

    try:
        yield {
            "db_file": db_file,
            "sqlite_sync_url": sqlite_sync_url,
            "sqlite_async_url": sqlite_async_url,
            "bind_new_app_engine": bind_new_app_engine,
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
        for eng in active_engines:
            try:
                asyncio.run(eng.dispose())
            except Exception:
                pass


def _create_and_generate(
    client: TestClient,
    headers: Dict[str, str],
    *,
    title: str,
    description: str = TICKET_DESC,
) -> tuple[str, Dict[str, Any]]:
    create_res = client.post(
        "/api/tickets",
        json={
            "title": title,
            "description": description,
            "product_code": "DRIVES",
            "category_code": "TECHNICAL_ESCALATION",
            "priority": "HIGH",
        },
        headers=headers,
    )
    assert create_res.status_code == 201, create_res.text
    ticket_id = create_res.json()["id"]

    gen_res = client.post(
        f"/api/tickets/{ticket_id}/copilot/generate",
        json={"ticket_description": description},
        headers=headers,
    )
    assert gen_res.status_code == 200, gen_res.text
    return ticket_id, gen_res.json()


def test_0_migration_009_and_orm_models_are_idempotent_and_non_destructive():
    """Verify Migration 009 & 001_initial_schema define ai_usage_meters safely with zero destructive DDL."""
    assert MIGRATION_009.exists(), "009_add_ai_usage_meters.sql must exist"
    sql_009 = MIGRATION_009.read_text(encoding="utf-8")
    sql_001 = INITIAL_SCHEMA.read_text(encoding="utf-8")

    for forbidden in ("DROP TABLE", "DROP COLUMN", "TRUNCATE", "RENAME COLUMN"):
        assert not re.search(rf"\b{forbidden}\b", sql_009, re.IGNORECASE), (
            f"Forbidden destructive SQL '{forbidden}' found in 009_add_ai_usage_meters.sql"
        )

    assert "CREATE TABLE IF NOT EXISTS ai_usage_meters" in sql_009
    assert "CREATE TABLE IF NOT EXISTS ai_package_usage_meters" in sql_009
    assert "CREATE TABLE IF NOT EXISTS ai_usage_meters" in sql_001

    expected_meter_cols = {
        "id",
        "year_month",
        "package_count",
        "call_count",
        "total_calls",
        "success_calls",
        "failed_calls",
        "retry_calls",
        "hold_calls",
        "input_tokens",
        "output_tokens",
        "created_at",
        "updated_at",
    }
    assert expected_meter_cols <= set(AIUsageMeter.__table__.columns.keys())
    assert {
        "id",
        "year_month",
        "package_key",
        "is_counted_package",
        "call_count",
        "success_calls",
        "failed_calls",
        "retry_calls",
        "hold_calls",
    } <= set(AIPackageUsageMeter.__table__.columns.keys())


def test_1_b03_real_api_calls_count_toward_monthly_budget_and_trigger_hold(
    crm106_sqlite_env, monkeypatch: pytest.MonkeyPatch
):
    """Test 1 (B03): GEMINI_MAX_MONTHLY_CALLS=2 -> 2 real generate calls COMPLETED, 3rd returns HOLD + BUDGET_EXHAUSTED + manual_fallback."""
    monkeypatch.setenv("GEMINI_MAX_MONTHLY_CALLS", "2")
    staff_headers = crm106_sqlite_env["staff_headers"]
    engineer_headers = crm106_sqlite_env["engineer_headers"]

    with TestClient(app) as client:
        t1, body1 = _create_and_generate(client, staff_headers, title="CRM-106 B03 Ticket 1")
        t2, body2 = _create_and_generate(client, staff_headers, title="CRM-106 B03 Ticket 2")

        summary_after_2 = copilot_repository.get_telemetry_summary()
        assert body1["status"] == "COMPLETED"
        assert body2["status"] == "COMPLETED"
        assert summary_after_2["total_calls"] == 2
        assert summary_after_2["package_count"] == 2
        assert summary_after_2["by_status"]["SUCCESS"] == 2
        assert summary_after_2["input_tokens"] > 0
        assert summary_after_2["output_tokens"] > 0

        # Lượt thứ 3 vượt trần 2 lượt/tháng -> lập tức trả HOLD + BUDGET_EXHAUSTED + manual_fallback
        t3, body3 = _create_and_generate(client, staff_headers, title="CRM-106 B03 Ticket 3")
        assert body3["status"] == "HOLD"
        assert body3["hold_reason_code"] == "BUDGET_EXHAUSTED"
        assert body3["hold_reason"] and "2" in body3["hold_reason"]
        fallback = body3["manual_fallback"]
        assert isinstance(fallback, dict)
        assert fallback["search_keywords"] and "SD700" in fallback["search_keywords"]
        assert any("biến tần" == kw.lower() or "quá dòng" == kw.lower() for kw in fallback["search_keywords"])
        assert "SongNhat" in fallback["response_template"]

        summary_after_3 = copilot_repository.get_telemetry_summary()
        assert summary_after_3["total_calls"] >= 2
        assert summary_after_3["by_status"]["SUCCESS"] == 2
        assert summary_after_3["by_status"]["HOLD_BLOCKED"] == 1
        assert summary_after_3["package_count"] == 2

        # Gói HOLD lưu trong DB không được phép export PDF (409)
        export_res = client.get(f"/api/v1/copilot/{t3}/export", headers=engineer_headers)
        assert export_res.status_code == 409, export_res.text

        # Đối soát với bảng copilot_packages
        reconciled = copilot_repository.reconcile_with_copilot_packages()
        assert reconciled["copilot_packages_total"] == 3
        assert reconciled["copilot_packages_completed"] == 2
        assert reconciled["copilot_packages_hold"] == 1
        assert t1 != t2 != t3


def test_2_b04_counters_and_package_caps_survive_process_restart(
    crm106_sqlite_env, monkeypatch: pytest.MonkeyPatch
):
    """Test 2 (B04): Sau 2 lượt gọi thành công, xóa sạch RAM + đóng engine + mở phiên mới trỏ cùng DB -> bộ đếm vẫn là 2 và lượt 3 vẫn HOLD."""
    monkeypatch.setenv("GEMINI_MAX_MONTHLY_CALLS", "2")
    staff_headers = crm106_sqlite_env["staff_headers"]
    bind_new_app_engine: Callable[[], Any] = crm106_sqlite_env["bind_new_app_engine"]
    sqlite_sync_url: str = crm106_sqlite_env["sqlite_sync_url"]

    # Tiến trình 1: thực hiện 2 lượt gọi thành công
    with TestClient(app) as client_before_restart:
        _, b1 = _create_and_generate(client_before_restart, staff_headers, title="CRM-106 Restart 1")
        t2, b2 = _create_and_generate(client_before_restart, staff_headers, title="CRM-106 Restart 2")
        assert [b1["status"], b2["status"]] == ["COMPLETED", "COMPLETED"]
        assert copilot_repository.get_monthly_call_count() == 2

    # Mô phỏng khởi động lại tiến trình Backend: xóa sạch mọi biến in-memory, cache engine và reload module
    copilot_repository._TELEMETRY_LOG.clear()
    copilot_repository.clear_engine_cache()
    revocation_repository.clear_engine_cache()
    reset_approval_cache()
    reset_process_store()
    reloaded_repo = importlib.reload(copilot_repository)
    reloaded_repo.configure_database_url(sqlite_sync_url)
    assert reloaded_repo._TELEMETRY_LOG == []

    # Sau restart, đọc lại từ file DB phải giữ nguyên 2 lượt gọi & 2 gói
    assert reloaded_repo.get_monthly_call_count() == 2
    assert reloaded_repo.get_monthly_package_count() == 2
    assert reloaded_repo.get_package_call_count(t2) == 1
    summary_restarted = reloaded_repo.get_telemetry_summary()
    assert summary_restarted["total_calls"] == 2
    assert summary_restarted["by_status"] == {"SUCCESS": 2}

    # Tiến trình 2 (engine mới + TestClient mới trên cùng file DB): lượt gọi thứ 3 vẫn bị chặn HOLD + BUDGET_EXHAUSTED
    bind_new_app_engine()
    with TestClient(app) as client_after_restart:
        _, b3 = _create_and_generate(client_after_restart, staff_headers, title="CRM-106 Restart 3")
        assert b3["status"] == "HOLD"
        assert b3["hold_reason_code"] == "BUDGET_EXHAUSTED"
        assert b3["manual_fallback"]["search_keywords"]

        # Xác minh giới hạn 2 lượt/gói cũng bền vững qua restart khi nâng trần tháng
        monkeypatch.setenv("GEMINI_MAX_MONTHLY_CALLS", "100")
        gen_t2_second = client_after_restart.post(
            f"/api/tickets/{t2}/copilot/generate",
            json={"ticket_description": TICKET_DESC},
            headers=staff_headers,
        )
        assert gen_t2_second.status_code == 200
        assert gen_t2_second.json()["status"] == "COMPLETED"
        assert reloaded_repo.get_package_call_count(t2) == 2

        # Restart lần 2 rồi gọi lần thứ 3 trên cùng ticket t2 -> phải bị chặn PACKAGE_CALL_CAP_EXCEEDED
        reloaded_repo._TELEMETRY_LOG.clear()
        reloaded_repo.clear_engine_cache()
        assert reloaded_repo.get_package_call_count(t2) == 2

        gen_t2_third = client_after_restart.post(
            f"/api/tickets/{t2}/copilot/generate",
            json={"ticket_description": TICKET_DESC},
            headers=staff_headers,
        )
        assert gen_t2_third.status_code == 200
        assert gen_t2_third.json()["status"] == "HOLD"
        assert gen_t2_third.json()["hold_reason_code"] == "PACKAGE_CALL_CAP_EXCEEDED"


def test_3_monthly_package_cap_and_failed_hold_status_metering(
    crm106_sqlite_env, monkeypatch: pytest.MonkeyPatch
):
    """Test 3: Xác minh trần gói tháng (GEMINI_MAX_MONTHLY_PACKAGES=2) và đếm đủ SUCCESS, FAILED, HOLD_BLOCKED."""
    monkeypatch.setenv("GEMINI_MAX_MONTHLY_CALLS", "1600")
    monkeypatch.setenv("GEMINI_MAX_MONTHLY_PACKAGES", "2")
    staff_headers = crm106_sqlite_env["staff_headers"]

    with TestClient(app) as client:
        # Gói 1: Thành công (SUCCESS)
        _, pkg1 = _create_and_generate(client, staff_headers, title="CRM-106 PkgCap 1")
        assert pkg1["status"] == "COMPLETED"

        # Gói 2: Mô phỏng lỗi gọi Gemini thật (FAILED -> fallback draft nhưng telemetry ghi FAILED và tính gói 2)
        monkeypatch.setenv("GEMINI_API_KEY", "test-dummy-gemini-key")
        with patch(
            "app.services.copilot_engine.call_gemini_api",
            new=AsyncMock(side_effect=RuntimeError("Gemini upstream HTTP 503")),
        ):
            _, pkg2 = _create_and_generate(client, staff_headers, title="CRM-106 PkgCap 2")
        monkeypatch.setenv("GEMINI_API_KEY", "")
        # CRM-148 / SUP 08: When GEMINI_API_KEY is set and Gemini fails, return HOLD + PROVIDER_UNAVAILABLE + manual_fallback (never silent COMPLETED).
        assert pkg2["status"] == "HOLD"
        assert pkg2["hold_reason_code"] == "PROVIDER_UNAVAILABLE"
        assert pkg2["manual_fallback"] and pkg2["manual_fallback"]["search_keywords"]

        assert copilot_repository.get_monthly_package_count() == 2

        # Gói 3: Đã chạm trần 2 gói/tháng -> chặn ngay HOLD + BUDGET_EXHAUSTED
        _, pkg3 = _create_and_generate(client, staff_headers, title="CRM-106 PkgCap 3")
        assert pkg3["status"] == "HOLD"
        assert pkg3["hold_reason_code"] == "BUDGET_EXHAUSTED"
        assert "2 gói hỗ trợ/tháng" in pkg3["hold_reason"]
        assert pkg3["manual_fallback"]["search_keywords"]
        assert "SongNhat" in pkg3["manual_fallback"]["response_template"]

        summary = copilot_repository.get_telemetry_summary()
        assert summary["package_count"] == 2
        assert summary["by_status"]["SUCCESS"] == 1
        assert summary["by_status"]["FAILED"] == 1
        assert summary["by_status"]["HOLD_BLOCKED"] == 1
        assert summary["total_calls"] == 3 == copilot_repository.get_monthly_call_count()

        # Kiểm tra endpoint GET /api/copilot/budget phản ánh chính xác trạng thái chạm trần từ DB (MANAGER/ADMIN only)
        assert client.get("/api/copilot/budget", headers=staff_headers).status_code == 403
        budget_res = client.get("/api/copilot/budget", headers=crm106_sqlite_env["manager_headers"])
        assert budget_res.status_code == 200, budget_res.text
        budget_body = budget_res.json()
        assert budget_body["package_count"] == 2
        assert budget_body["max_monthly_packages"] == 2
        assert budget_body["remaining_packages"] == 0
        assert budget_body["is_budget_exhausted"] is True


def test_4_custom_sqlite_engine_without_usage_tables_auto_initializes(monkeypatch: pytest.MonkeyPatch):
    """Test 4: Custom SQLite in-memory engine that creates only legacy tables (without Base.metadata.create_all) auto-initializes usage meter tables."""
    from sqlalchemy import create_engine, inspect as sa_inspect
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from app.services.copilot_engine import run_copilot_pipeline
    from models import Category, CopilotPackage, KnowledgePassage, Product, Ticket

    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    copilot_repository.clear_engine_cache()
    copilot_repository.configure_database_url(None)

    custom_engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    # Cố tình chỉ tạo các bảng cũ mà KHÔNG gọi Base.metadata.create_all(custom_engine)
    for legacy_tbl in (
        Product.__table__,
        Category.__table__,
        KnowledgePassage.__table__,
        Ticket.__table__,
        CopilotPackage.__table__,
    ):
        legacy_tbl.create(bind=custom_engine, checkfirst=True)

    assert not sa_inspect(custom_engine).has_table("ai_usage_meters")
    assert not sa_inspect(custom_engine).has_table("ai_package_usage_meters")

    CustomSession = sessionmaker(bind=custom_engine, expire_on_commit=False)
    session = CustomSession()
    try:
        pkg = asyncio.run(
            run_copilot_pipeline(
                ticket_description=TICKET_DESC,
                db=session,
                api_key="",
                limit=3,
            )
        )
        assert pkg.status == "COMPLETED"
        assert sa_inspect(custom_engine).has_table("ai_usage_meters")
        assert sa_inspect(custom_engine).has_table("ai_package_usage_meters")
        assert copilot_repository.get_monthly_call_count(session) == 1
        summary = copilot_repository.get_telemetry_summary(session)
        assert summary["total_calls"] == 1
        assert summary["by_status"] == {"SUCCESS": 1}
    finally:
        session.close()
        custom_engine.dispose()
        copilot_repository.clear_engine_cache()


def test_5_async_session_bound_to_aiosqlite_resolves_sync_engine_with_usage_tables(
    monkeypatch: pytest.MonkeyPatch,
):
    """Test 5: AsyncSession (sqlite+aiosqlite) without usage tables -> sync engine resolved by the repository gets tables; stale id() cache cannot skip creation."""
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    monkeypatch.delenv("DATABASE_URL", raising=False)
    copilot_repository.clear_engine_cache()
    copilot_repository.configure_database_url(None)
    # Mô phỏng id() cũ bị tái sử dụng sau khi engine bị GC: id nằm trong tập nhưng không có weakref sống
    copilot_repository._INITIALIZED_ENGINE_IDS.update({id(object()) for _ in range(5)})

    async_engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Session = sessionmaker(bind=async_engine, class_=AsyncSession, expire_on_commit=False)

    async def _run() -> dict:
        async with Session() as session:
            copilot_repository.record_llm_telemetry(session, ticket_id="async-t1", status="SUCCESS", input_tokens=5, output_tokens=7)
            return copilot_repository.get_telemetry_summary(session)

    try:
        summary = asyncio.run(_run())
        assert summary["total_calls"] == 1
        assert summary["by_status"] == {"SUCCESS": 1}
    finally:
        asyncio.run(async_engine.dispose())
        copilot_repository.clear_engine_cache()
