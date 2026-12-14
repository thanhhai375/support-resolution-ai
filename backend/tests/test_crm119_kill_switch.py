"""CRM-119: Automated backend tests for the AI Emergency Kill Switch.

Run from the backend directory:
    python -m pytest -v tests/test_crm119_kill_switch_passed.py

This file contains the backend test cases KS-05..KS-16 from the verified
CRM-119 suite. It relies on the project's existing fixtures in tests/conftest.py:
e2e_client, e2e_tokens, e2e_sql, e2e_users.

Use a disposable test database configured by the project's E2E_DATABASE_URL.
Do not point this test suite at production data.
"""
from __future__ import annotations

import asyncio
import uuid

import pytest


TEST_DESCRIPTION = "Kiểm thử Kill Switch: thiết bị không khởi động sau cập nhật firmware"
ADMIN_PATH = "/api/v1/admin/ai-kill-switch"
GENERATION_PATHS = ("/api/copilot/analyze", "/api/copilot/generate")


@pytest.fixture
def ks_restore_enabled(e2e_client, e2e_tokens):
    """Prepare a known ON state and restore ON after each test."""
    headers = e2e_tokens["admin"]
    setup = e2e_client.patch(
        ADMIN_PATH,
        headers=headers,
        json={"enabled": True, "reason": "test setup: ensure AI enabled"},
    )
    assert setup.status_code == 200, f"Cannot prepare Kill Switch: {setup.text}"
    try:
        yield
    finally:
        cleanup = e2e_client.patch(
            ADMIN_PATH,
            headers=headers,
            json={"enabled": True, "reason": "test cleanup: restore AI enabled"},
        )
        assert cleanup.status_code == 200, f"Could not restore Kill Switch: {cleanup.text}"


def _set_switch(client, headers, enabled: bool, reason: str):
    response = client.patch(
        ADMIN_PATH,
        headers=headers,
        json={"enabled": enabled, "reason": reason},
    )
    assert response.status_code == 200, response.text
    assert response.json()["enabled"] is enabled
    return response


def test_ks05_admin_can_read_current_switch_state(e2e_client, e2e_tokens, ks_restore_enabled):
    response = e2e_client.get(ADMIN_PATH, headers=e2e_tokens["admin"])
    assert response.status_code == 200, response.text
    assert response.json()["key"] == "ai_generation_enabled"
    assert response.json()["enabled"] is True
    assert response.json()["status"] == "ENABLED"


def test_ks06_manager_can_read_current_switch_state(e2e_client, e2e_tokens, ks_restore_enabled):
    response = e2e_client.get(ADMIN_PATH, headers=e2e_tokens["manager"])
    assert response.status_code == 200, response.text
    assert response.json()["enabled"] is True


def test_ks07_staff_cannot_read_admin_switch_state(e2e_client, e2e_tokens, ks_restore_enabled):
    response = e2e_client.get(ADMIN_PATH, headers=e2e_tokens["staff"])
    assert response.status_code == 403, response.text


def test_ks08_staff_and_engineer_cannot_toggle_switch(e2e_client, e2e_tokens, ks_restore_enabled):
    for role in ("staff", "engineer"):
        response = e2e_client.patch(
            ADMIN_PATH,
            headers=e2e_tokens[role],
            json={"enabled": False, "reason": f"unauthorized attempt by {role}"},
        )
        assert response.status_code == 403, f"{role}: {response.status_code} {response.text}"

    state = e2e_client.get(ADMIN_PATH, headers=e2e_tokens["admin"])
    assert state.status_code == 200, state.text
    assert state.json()["enabled"] is True, "Unauthorized PATCH changed the control state"


def test_ks09_disabling_without_reason_is_rejected(e2e_client, e2e_tokens, ks_restore_enabled):
    response = e2e_client.patch(
        ADMIN_PATH,
        headers=e2e_tokens["admin"],
        json={"enabled": False},
    )
    assert response.status_code == 422, response.text
    state = e2e_client.get(ADMIN_PATH, headers=e2e_tokens["admin"])
    assert state.status_code == 200, state.text
    assert state.json()["enabled"] is True


def test_ks10_admin_can_disable_and_state_persists_in_postgres(
    e2e_client, e2e_tokens, e2e_sql, e2e_users, ks_restore_enabled
):
    reason = f"KS-10 persistence verification {uuid.uuid4()}"
    _set_switch(e2e_client, e2e_tokens["admin"], False, reason)

    read_back = e2e_client.get(ADMIN_PATH, headers=e2e_tokens["manager"])
    assert read_back.status_code == 200, read_back.text
    assert read_back.json()["enabled"] is False
    assert read_back.json()["status"] == "DISABLED"
    assert read_back.json()["fallback"]["knowledge_base_path"] == "/api/knowledge"

    rows = e2e_sql(
        "SELECT value, updated_by, reason FROM system_controls WHERE key = %s",
        ("ai_generation_enabled",),
    )
    assert rows and rows[0][0] is False
    assert rows[0][1] == e2e_users["admin"]["email"]
    assert rows[0][2] == reason


def test_ks11_analyze_and_generate_apis_are_blocked_when_disabled(
    e2e_client, e2e_tokens, ks_restore_enabled
):
    _set_switch(e2e_client, e2e_tokens["admin"], False, "KS-11 verify API emergency block")
    payload = {"ticket_description": TEST_DESCRIPTION}
    for path in GENERATION_PATHS:
        response = e2e_client.post(path, headers=e2e_tokens["admin"], json=payload)
        assert response.status_code == 503, f"{path}: {response.status_code} {response.text}"
        detail = response.json()["detail"]
        assert detail["code"] == "AI_EMERGENCY_DISABLED"
        assert detail["fallback"]["knowledge_base_path"] == "/api/knowledge"


def test_ks12_engine_returns_hold_without_calling_provider(monkeypatch):
    from app.services import copilot_engine

    async def disabled_control(_db=None):
        return False

    provider_calls = []

    async def provider_spy(**kwargs):
        provider_calls.append(kwargs)
        raise AssertionError("Provider must not be called while Kill Switch is OFF")

    monkeypatch.setattr(copilot_engine, "is_ai_generation_enabled", disabled_control)
    package = asyncio.run(
        copilot_engine.run_copilot_pipeline(
            ticket_description=TEST_DESCRIPTION,
            model_caller=provider_spy,
        )
    )
    assert package.status == "HOLD"
    assert package.hold_reason_code == "AI_EMERGENCY_DISABLED"
    assert provider_calls == []


def test_ks13_knowledge_base_manual_fallback_remains_available(
    e2e_client, e2e_tokens, ks_restore_enabled
):
    _set_switch(e2e_client, e2e_tokens["admin"], False, "KS-13 verify manual knowledge fallback")
    response = e2e_client.get("/api/knowledge/passages", headers=e2e_tokens["staff"])
    assert response.status_code == 200, response.text
    assert isinstance(response.json(), (dict, list))


def test_ks14_admin_can_reenable_switch_and_state_is_enabled(
    e2e_client, e2e_tokens, ks_restore_enabled
):
    _set_switch(e2e_client, e2e_tokens["admin"], False, "KS-14 disable before recovery")
    _set_switch(e2e_client, e2e_tokens["admin"], True, "KS-14 restore normal operation")
    response = e2e_client.get(ADMIN_PATH, headers=e2e_tokens["manager"])
    assert response.status_code == 200, response.text
    assert response.json()["enabled"] is True
    assert response.json()["status"] == "ENABLED"
    assert response.json()["fallback"] is None


def test_ks15_generation_route_passes_emergency_gate_after_reenable(
    e2e_client, e2e_tokens, monkeypatch, ks_restore_enabled
):
    from app.api.v1 import camunda_workflow

    _set_switch(e2e_client, e2e_tokens["admin"], False, "KS-15 prepare recovery test")
    _set_switch(e2e_client, e2e_tokens["admin"], True, "KS-15 re-enable before generation")

    class FakePackage:
        def model_dump(self, mode="json"):
            return {
                "intent": "SERVICE_PROGRESS",
                "is_hazard_escalated": False,
                "status": "COMPLETED",
                "message": "mock pipeline reached after re-enable",
            }

    async def fake_pipeline(**_kwargs):
        return FakePackage()

    async def fake_start_process(**_kwargs):
        return None

    monkeypatch.setattr(camunda_workflow, "run_copilot_pipeline", fake_pipeline)
    monkeypatch.setattr(camunda_workflow, "start_ticket_triage_process", fake_start_process)

    response = e2e_client.post(
        "/api/copilot/analyze",
        headers=e2e_tokens["admin"],
        json={"ticket_description": TEST_DESCRIPTION},
    )
    assert response.status_code == 200, response.text
    assert response.json()["message"] == "mock pipeline reached after re-enable"


def test_ks16_audit_log_records_actor_reason_and_both_transitions(
    e2e_client, e2e_tokens, e2e_sql, e2e_users, ks_restore_enabled
):
    off_reason = f"KS-16 audit OFF {uuid.uuid4()}"
    on_reason = f"KS-16 audit ON {uuid.uuid4()}"
    _set_switch(e2e_client, e2e_tokens["admin"], False, off_reason)
    _set_switch(e2e_client, e2e_tokens["admin"], True, on_reason)

    rows = e2e_sql(
        """
        SELECT actor_email, actor_role, action, details
          FROM audit_logs
         WHERE action = 'AI_KILL_SWITCH_TOGGLE'
           AND actor_email = %s
           AND (details->>'reason' = %s OR details->>'reason' = %s)
         ORDER BY created_at DESC
        """,
        (e2e_users["admin"]["email"], off_reason, on_reason),
    )
    assert len(rows) >= 2, f"Expected two audit records, got: {rows!r}"
    details = [row[3] for row in rows]
    assert any(item.get("enabled") is False and item.get("reason") == off_reason for item in details)
    assert any(item.get("enabled") is True and item.get("reason") == on_reason for item in details)
    assert all(row[0] == e2e_users["admin"]["email"] for row in rows)
    assert all(str(row[1]).lower() in {"admin", "administrator"} for row in rows)
    assert all(row[2] == "AI_KILL_SWITCH_TOGGLE" for row in rows)
