"""CRM-119 / SEC-08: Persistent AI Kill-Switch fail-closed tests."""

import asyncio
from types import SimpleNamespace

import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.services.copilot_engine import _read_ai_kill_switch
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient
from app.main import app, get_current_user
from app.api.v1 import camunda_workflow

async def _create_sqlite_session(enabled: bool, reason: str | None = None):
    """Create an isolated SQLite session with a persisted Kill-Switch row."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    async with engine.begin() as connection:
        await connection.execute(text(
            """
            CREATE TABLE system_controls (
                control_key VARCHAR(64) PRIMARY KEY,
                is_enabled BOOLEAN NOT NULL DEFAULT 1,
                reason TEXT,
                updated_by VARCHAR(255),
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
            """
        ))
        await connection.execute(
            text(
                """
                INSERT INTO system_controls (control_key, is_enabled, reason)
                VALUES (:key, :enabled, :reason)
                """
            ),
            {
                "key": "ai_generation_enabled",
                "enabled": enabled,
                "reason": reason,
            },
        )

    session = AsyncSession(engine, expire_on_commit=False)
    return engine, session


def test_crm119_kill_switch_enabled_allows_generation():
    async def _run():
        engine, session = await _create_sqlite_session(True)

        try:
            enabled, reason = await _read_ai_kill_switch(session)

            assert enabled is True
            assert reason is None
        finally:
            await session.close()
            await engine.dispose()

    asyncio.run(_run())


def test_crm119_kill_switch_disabled_preserves_reason():
    async def _run():
        expected_reason = "Emergency maintenance"

        engine, session = await _create_sqlite_session(
            False,
            expected_reason,
        )

        try:
            enabled, reason = await _read_ai_kill_switch(session)

            assert enabled is False
            assert reason == expected_reason
        finally:
            await session.close()
            await engine.dispose()

    asyncio.run(_run())


class _EmptyResult:
    def first(self):
        return None


class _MissingPostgresControlSession:
    """Simulate PostgreSQL where the control row is missing."""

    def get_bind(self):
        return SimpleNamespace(
            dialect=SimpleNamespace(name="postgresql")
        )

    async def execute(self, statement):
        return _EmptyResult()


def test_crm119_missing_postgres_control_fails_closed():
    async def _run():
        enabled, reason = await _read_ai_kill_switch(
            _MissingPostgresControlSession()
        )

        assert enabled is False
        assert reason is None

    asyncio.run(_run())


class _BrokenPostgresSession:
    """Simulate a real PostgreSQL connection failure."""

    def get_bind(self):
        return SimpleNamespace(
            dialect=SimpleNamespace(name="postgresql")
        )

    async def execute(self, statement):
        raise OperationalError(
            "SELECT is_enabled, reason FROM system_controls",
            {},
            ConnectionError("PostgreSQL connection refused"),
        )


def test_crm119_database_connection_failure_never_allows_ai():
    async def _run():
        with pytest.raises(OperationalError):
            await _read_ai_kill_switch(_BrokenPostgresSession())

    asyncio.run(_run())

def test_crm119_api_kill_switch_disabled_returns_hold_without_pipeline(monkeypatch):
    """SEC-08: API must block generation before invoking the AI pipeline."""

    async def override_get_db():
        # Fake DB session: no real database connection.
        yield object()

    def override_current_user():
        return {
            "id": "00000000-0000-0000-0000-000000000001",
            "email": "admin@example.com",
            "role": "administrator",
        }

    # Override authentication and database dependencies.
    monkeypatch.setitem(
        app.dependency_overrides,
        camunda_workflow.get_db,
        override_get_db,
    )
    monkeypatch.setitem(
        app.dependency_overrides,
        get_current_user,
        override_current_user,
    )

    # Simulate Kill Switch OFF.
    enabled_mock = AsyncMock(return_value=False)
    reason_mock = AsyncMock(return_value="SEC-08 test: emergency disabled")
    pipeline_mock = AsyncMock(
        side_effect=AssertionError("AI pipeline must not be called")
    )

    monkeypatch.setattr(
        camunda_workflow,
        "is_ai_generation_enabled",
        enabled_mock,
    )
    monkeypatch.setattr(
        camunda_workflow,
        "get_ai_generation_disabled_reason",
        reason_mock,
    )
    monkeypatch.setattr(
        camunda_workflow,
        "run_copilot_pipeline",
        pipeline_mock,
    )

    response = TestClient(app).post(
        "/api/copilot/analyze",
        json={
            "ticket_description": (
                "DEMO SEC-08 synthetic test: abnormal motor vibration."
            ),
            "limit": 1,
        },
    )

    assert response.status_code == 503

    detail = response.json()["detail"]
    assert detail["code"] == "AI_EMERGENCY_DISABLED"
    assert detail["status"] == "HOLD"
    assert detail["reason"] == "SEC-08 test: emergency disabled"

    enabled_mock.assert_awaited_once()
    reason_mock.assert_awaited_once()
    pipeline_mock.assert_not_awaited()