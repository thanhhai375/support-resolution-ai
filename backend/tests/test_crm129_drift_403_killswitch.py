"""CRM-129 – 403 nhất quán khi thu hồi (PENDING/APPROVED), source version drift và Kill-Switch SEC 08.

Chạy sau khi develop-from-main đã có CRM-114 (PR #102) và CRM-119 (PR #104). Cần Docker Desktop bật.
Trong thư mục backend/:
    $env:E2E_EVIDENCE_DIR = "..\\docs\\qa\\evidence"
    python -m pytest tests/test_crm129_drift_403_killswitch.py -v --junitxml=../docs/qa/evidence/crm129-drift-403-killswitch.xml
"""
from __future__ import annotations

import json

import pytest

from tests import crm104_qa_helpers as s

ANALYZE = "/api/copilot/analyze"
KILL_SWITCH = "/api/v1/admin/ai-kill-switch"


@pytest.fixture(scope="module")
def ingested(e2e_client, e2e_tokens):
    s.ingest_knowledge(e2e_client, e2e_tokens["staff"])


# ───────────────────── 403 nhất quán khi thu hồi lúc PENDING và APPROVED ─────────────────────

def test_revocation_returns_403_for_pending_and_approved(e2e_client, e2e_tokens, e2e_users, e2e_pg_url, ingested):
    staff, admin, engineer = e2e_tokens["staff"], e2e_tokens["admin"], e2e_tokens["engineer"]
    ticket_id = s.create_ticket(e2e_client, staff, title="CRM129 403 consistency")
    s.generate_package(e2e_client, staff, ticket_id)
    source_id = s.pick_source_id(s.cited_citations(e2e_pg_url, ticket_id))
    results: dict[str, int] = {}
    try:
        # 1) PENDING, chưa thu hồi: chưa được xuất (409)
        base = s.export_pdf(e2e_client, staff, ticket_id)
        results["pending_baseline"] = base.status_code
        assert base.status_code == 409, base.text[:300]

        # 2) PENDING + thu hồi nguồn -> 403
        assert s.revoke(e2e_client, admin, "source", source_id).status_code == 200
        res = s.export_pdf(e2e_client, staff, ticket_id)
        results["pending_source_revoked"] = res.status_code
        assert res.status_code == 403, res.text[:300]
        assert not res.content.startswith(b"%PDF")
        s.restore(e2e_client, admin, "source", source_id)

        # 3) PENDING + thu hồi ca -> 403
        assert s.revoke(e2e_client, admin, "case", ticket_id).status_code == 200
        res = s.export_pdf(e2e_client, staff, ticket_id)
        results["pending_case_revoked"] = res.status_code
        assert res.status_code == 403, res.text[:300]
        s.restore(e2e_client, admin, "case", ticket_id)

        # 4) APPROVED + thu hồi nguồn -> 403
        s.approve(e2e_client, engineer, e2e_users["engineer"]["email"], ticket_id)
        assert s.export_pdf(e2e_client, staff, ticket_id).status_code == 200
        assert s.revoke(e2e_client, admin, "source", source_id).status_code == 200
        res = s.export_pdf(e2e_client, staff, ticket_id)
        results["approved_source_revoked"] = res.status_code
        assert res.status_code == 403, res.text[:300]
        assert not res.content.startswith(b"%PDF")
    finally:
        s.restore(e2e_client, admin, "source", source_id)
        s.restore(e2e_client, admin, "case", ticket_id)
        s.save_evidence("crm129_revocation_403.json", json.dumps(results, indent=2))


# ───────────────────────── Source version drift sau phê duyệt ─────────────────────────

def test_source_version_drift_blocks_export_409_then_reapprove_recovers(
    e2e_client, e2e_tokens, e2e_users, e2e_pg_url, ingested
):
    staff, engineer = e2e_tokens["staff"], e2e_tokens["engineer"]
    ticket_id = s.approved_ticket(e2e_client, e2e_tokens, e2e_users, e2e_pg_url, title="CRM129 drift")
    cits = [c for c in s.cited_citations(e2e_pg_url, ticket_id) if c.get("passage_id")]
    assert cits, "Gói không có trích dẫn nào gắn passage_id để kiểm thử drift"
    passage_id = str(cits[0]["passage_id"])
    rows = s.sql_read(e2e_pg_url, "SELECT metadata FROM knowledge_passages WHERE id = %s::uuid", (passage_id,))
    assert rows, "Không tìm thấy đoạn tri thức được trích dẫn trong DB"
    original = rows[0][0] if not isinstance(rows[0][0], str) else json.loads(rows[0][0])
    original = original or {}
    assert s.export_pdf(e2e_client, staff, ticket_id).status_code == 200, "Trước khi drift phải xuất được"
    try:
        s.sql_write(
            e2e_pg_url,
            "UPDATE knowledge_passages SET metadata = COALESCE(metadata, '{}'::jsonb) || %s::jsonb WHERE id = %s::uuid",
            (json.dumps({"revision": "Rev QA-DRIFT"}), passage_id),
        )
        blocked = s.export_pdf(e2e_client, staff, ticket_id)
        assert blocked.status_code == 409, blocked.text[:300]
        assert "SOURCE_VERSION_CHANGED" in blocked.text, blocked.text[:300]
        assert not blocked.content.startswith(b"%PDF")
        state = s.approval_state(e2e_client, staff, ticket_id)
        assert state.get("can_export") is False
        s.save_evidence("crm129_source_drift_409.json", json.dumps({"status": blocked.status_code, "detail": blocked.json()}, ensure_ascii=False, indent=2))

        # Duyệt lại -> bản khóa đồng bộ phiên bản mới, xuất lại được
        s.approve(e2e_client, engineer, e2e_users["engineer"]["email"], ticket_id)
        ok = s.export_pdf(e2e_client, staff, ticket_id)
        assert ok.status_code == 200, ok.text[:300]
    finally:
        s.sql_write(
            e2e_pg_url,
            "UPDATE knowledge_passages SET metadata = %s::jsonb WHERE id = %s::uuid",
            (json.dumps(original), passage_id),
        )


# ───────────────────────────── Kill-Switch SEC 08 ─────────────────────────────

def test_kill_switch_requires_admin_and_reason(e2e_client, e2e_tokens):
    staff, manager, admin = e2e_tokens["staff"], e2e_tokens["manager"], e2e_tokens["admin"]
    assert e2e_client.patch(KILL_SWITCH, json={"enabled": False, "reason": "QA"}, headers=staff).status_code == 403
    assert e2e_client.patch(KILL_SWITCH, json={"enabled": False, "reason": "QA"}, headers=manager).status_code == 403
    assert e2e_client.get(KILL_SWITCH, headers=staff).status_code == 403
    # Tắt mà không có lý do -> 422, trạng thái không đổi
    res = e2e_client.patch(KILL_SWITCH, json={"enabled": False}, headers=admin)
    assert res.status_code == 422, res.text
    res = e2e_client.patch(KILL_SWITCH, json={"enabled": False, "reason": "   "}, headers=admin)
    assert res.status_code == 422, res.text


def test_kill_switch_blocks_ai_generation_and_writes_audit_log(
    e2e_client, e2e_tokens, e2e_pg_url, ingested
):
    staff, admin = e2e_tokens["staff"], e2e_tokens["admin"]
    reason = s.unique("QA-SEC08-drill")
    evidence: dict = {}
    try:
        # Đặt trạng thái bật rõ ràng, kiểm tra AI chạy bình thường
        assert e2e_client.patch(KILL_SWITCH, json={"enabled": True}, headers=admin).status_code == 200
        normal = e2e_client.post(ANALYZE, json={"ticket_description": s.NORMAL_TEXT}, headers=staff)
        assert normal.status_code == 200, normal.text[:300]
        assert (normal.json().get("status") or "") != "HOLD" or "AI_EMERGENCY" not in normal.text

        # Tắt Kill-Switch
        off = e2e_client.patch(KILL_SWITCH, json={"enabled": False, "reason": reason}, headers=admin)
        assert off.status_code == 200, off.text
        assert off.json()["enabled"] is False
        assert e2e_client.get(KILL_SWITCH, headers=admin).json()["enabled"] is False

        # POST /api/copilot/analyze bị chặn ngay: 503 + HOLD + manual_fallback
        blocked = e2e_client.post(ANALYZE, json={"ticket_description": s.NORMAL_TEXT}, headers=staff)
        evidence["analyze_status"] = blocked.status_code
        assert blocked.status_code == 503, blocked.text[:400]
        detail = blocked.json()["detail"]
        assert detail["code"] == "AI_EMERGENCY_DISABLED", detail
        assert detail["status"] == "HOLD"
        assert detail["manual_fallback"], detail
        assert reason in detail["reason"], detail

        # Sinh gói qua ticket cũng không được gọi AI: không có trích dẫn, có mã AI_EMERGENCY_DISABLED
        ticket_id = s.create_ticket(e2e_client, staff, title="CRM129 kill switch")
        gen = e2e_client.post(
            f"/api/tickets/{ticket_id}/copilot/generate", json={"ticket_description": s.NORMAL_TEXT}, headers=staff
        )
        evidence["generate_status"] = gen.status_code
        assert gen.status_code in (200, 503), gen.text[:400]
        assert "AI_EMERGENCY_DISABLED" in gen.text, gen.text[:400]
        if gen.status_code == 200:
            assert not (gen.json().get("citations") or []), "Kill-Switch tắt nhưng gói vẫn có trích dẫn từ AI"

        # Ghi audit_logs
        rows = s.sql_read(
            e2e_pg_url,
            "SELECT actor_role, details::text FROM audit_logs WHERE action = 'AI_KILL_SWITCH_TOGGLE'",
        ) or []
        mine = [r for r in rows if reason in (r[1] or "")]
        evidence["audit_rows_with_reason"] = len(mine)
        assert mine, "Không thấy dòng audit_logs AI_KILL_SWITCH_TOGGLE chứa lý do vừa tắt"
    finally:
        # Bật lại để không ảnh hưởng test khác, rồi kiểm tra AI chạy lại bình thường
        on = e2e_client.patch(KILL_SWITCH, json={"enabled": True}, headers=admin)
        assert on.status_code == 200, on.text
    after = e2e_client.post(ANALYZE, json={"ticket_description": s.NORMAL_TEXT}, headers=staff)
    evidence["analyze_after_reenable"] = after.status_code
    assert after.status_code == 200, after.text[:300]
    rows = s.sql_read(e2e_pg_url, "SELECT details::text FROM audit_logs WHERE action = 'AI_KILL_SWITCH_TOGGLE'") or []
    assert len(rows) >= 2, "Bật lại Kill-Switch cũng phải được ghi audit_logs"
    s.save_evidence("crm129_kill_switch.json", json.dumps(evidence, indent=2))
