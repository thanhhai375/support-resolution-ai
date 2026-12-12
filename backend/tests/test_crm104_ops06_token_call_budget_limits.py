"""CRM-104 / OPS 06 – Giới hạn call/token, lý do HOLD, fallback thủ công, bộ đếm (QA kiểm thử tự động).

RFP Annex D OPS 06: hết ngân sách call, token và cost thì phải nêu lý do và có fallback thủ công;
đếm job lỗi và job bị giữ; không cắt nội dung ngầm, không retry không đo đếm, không chi tiêu ngoài duyệt.
Jira CRM-95: trần 2 lượt gọi/gói, 8.000 input / 1.200 output tokens, 1.600 lượt gọi/tháng (đổi bằng biến
môi trường GEMINI_MAX_MONTHLY_CALLS hoặc COPILOT_MAX_MONTHLY_CALLS).

Hai nhóm test:
  A. Mức engine (không cần DB, mock truy xuất): kiểm tra trần, biên 8.000 ký tự, bộ đếm.
  B. Mức API thật (PostgreSQL + TestClient): kiểm tra hợp đồng HOLD và việc chạm trần qua luồng thật.

Chạy (cần Docker Desktop bật cho nhóm B), trong thư mục backend/:
    python -m pytest tests/test_crm104_ops06_token_call_budget_limits.py -v --junitxml=../docs/qa/evidence/crm104-ops06.xml

Test case tương ứng: TC-OPS06-xx trong docs/test-cases (bản nháp CRM-104).
Chưa có cơ chế để test: ngân sách chi phí (cost) -> TC-OPS06-14 ghi Blocked/Gap yêu cầu.
"""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, patch

import pytest

from app.repositories import copilot_repository as telemetry
from app.services.copilot_engine import run_copilot_pipeline
from tests import crm104_qa_helpers as s

TICKET = "Biến tần SD700 báo lỗi E001 quá dòng khi tăng tốc"
RETRIEVAL = "app.services.copilot_engine.search_knowledge_passages"


@pytest.fixture(autouse=True)
def _clean_telemetry():
    telemetry.reset_telemetry_counters()
    yield
    telemetry.reset_telemetry_counters()


def _run(description=TICKET, ticket_id="qa-t", caller=None, cap=100):
    with patch(RETRIEVAL, new=AsyncMock(return_value=[])):
        return asyncio.run(
            run_copilot_pipeline(
                ticket_description=description,
                ticket_id=ticket_id,
                model_caller=caller,
                max_monthly_calls=cap,
            )
        )


def _ok_llm(calls):
    def _caller(**_kwargs):
        calls.append(1)
        return "Phản hồi kỹ thuật hợp lệ cho biến tần SD700."

    return _caller


def _padded(length: int) -> str:
    """Chuỗi tiếng Việt có dấu, dài đúng `length` ký tự Unicode (không phải số byte)."""
    base = "Biến tần SD700 lỗi E001. "
    return base + "ế" * (length - len(base))


# ═══════════════════════ A. Mức engine ═══════════════════════

def test_ops06_a01_monthly_cap_holds_third_call_without_calling_llm():
    """TC-OPS06-01/02: trần tháng = 2 -> lượt 3 HOLD (BUDGET_EXHAUSTED), LLM chỉ gọi 2 lần, có fallback thủ công."""
    calls: list = []
    pkgs = [_run(ticket_id=f"qa-month-{i}", caller=_ok_llm(calls), cap=2) for i in range(3)]
    assert [p.status for p in pkgs[:2]] == ["COMPLETED", "COMPLETED"]
    third = pkgs[2]
    assert len(calls) == 2, "Lượt 3 không được gọi LLM"
    assert third.status == "HOLD"
    assert third.hold_reason_code == "BUDGET_EXHAUSTED"
    assert third.hold_reason
    fb = third.manual_fallback
    assert fb and fb["search_keywords"] and 0 < len(fb["search_keywords"]) <= 8
    assert "SongNhat" in fb["response_template"]


def test_ops06_a02_package_cap_two_calls_per_package():
    """TC-OPS06-03: một gói gọi quá 2 lượt -> lượt 3 HOLD (PACKAGE_CALL_CAP_EXCEEDED)."""
    calls: list = []
    for _ in range(2):
        _run(ticket_id="qa-pkg-cap", caller=_ok_llm(calls))
    third = _run(ticket_id="qa-pkg-cap", caller=_ok_llm(calls))
    assert len(calls) == 2
    assert third.status == "HOLD"
    assert third.hold_reason_code == "PACKAGE_CALL_CAP_EXCEEDED"
    assert third.manual_fallback


def test_ops06_a03_over_8000_chars_holds_instead_of_silent_truncation():
    """TC-OPS06-04: > 8.000 ký tự -> HOLD CONTEXT_CAP_EXCEEDED, LLM không được gọi, không cắt cụt âm thầm."""
    calls: list = []
    pkg = _run(description=_padded(8050), ticket_id="qa-long", caller=_ok_llm(calls))
    assert calls == [], "Không được gọi LLM với nội dung vượt trần (cắt ngầm sẽ khiến LLM được gọi)"
    assert pkg.status == "HOLD"
    assert pkg.hold_reason_code == "CONTEXT_CAP_EXCEEDED"
    assert pkg.hold_reason and "8000" in pkg.hold_reason.replace(".", "").replace(",", "")
    assert pkg.manual_fallback


@pytest.mark.parametrize(
    "length, expect_hold",
    [(7999, False), (8000, False), (8001, True)],
)
def test_ops06_a04_boundary_8000_unicode_characters(length, expect_hold):
    """TC-OPS06-05: biên 8.000 ký tự Unicode (có dấu tiếng Việt, tính ký tự chứ không tính byte)."""
    text = _padded(length)
    assert len(text) == length and len(text.encode("utf-8")) > length  # đúng là có ký tự đa byte
    calls: list = []
    pkg = _run(description=text, ticket_id=f"qa-boundary-{length}", caller=_ok_llm(calls))
    if expect_hold:
        assert pkg.status == "HOLD" and pkg.hold_reason_code == "CONTEXT_CAP_EXCEEDED"
        assert calls == []
    else:
        assert pkg.hold_reason_code != "CONTEXT_CAP_EXCEEDED", f"{length} ký tự không được vượt trần"


def test_ops06_a05_failed_and_held_jobs_are_counted():
    """TC-OPS06-07/08: đếm đủ job thành công, thất bại và bị giữ; tổng khớp số lượt."""

    def failing_llm(**_kwargs):
        raise RuntimeError("Provider 500")

    _run(ticket_id="qa-ok", caller=_ok_llm([]), cap=10)
    _run(ticket_id="qa-err", caller=failing_llm, cap=10)
    _run(description=_padded(8050), ticket_id="qa-hold", cap=10)

    summary = telemetry.get_telemetry_summary()
    by_status = summary["by_status"]
    assert by_status.get("SUCCESS") == 1, summary
    assert by_status.get("FAILED") == 1, summary
    assert by_status.get("HOLD_BLOCKED") == 1, summary
    assert summary["total_calls"] == sum(by_status.values()) == telemetry.get_monthly_call_count()


def test_ops06_a06_retries_are_metered_and_never_exceed_cap():
    """TC-OPS06-09: nếu LLM trả đầu ra quá dài, retry phải được đếm và tổng lượt của gói không vượt 2."""
    calls: list = []

    def too_long_llm(**_kwargs):
        calls.append(1)
        return "từ " * 400  # quá 180 từ -> engine yêu cầu rút gọn rồi gọi lại

    pkg = _run(ticket_id="qa-retry", caller=too_long_llm, cap=10)
    assert len(calls) <= 2, f"Engine gọi LLM {len(calls)} lần cho một gói (trần là 2)"
    metered = telemetry.get_telemetry_summary()["by_status"]
    print(f"[TC-OPS06-09] số lần gọi LLM = {len(calls)}, telemetry = {metered}, status = {pkg.status}")
    assert sum(metered.values()) >= 1, "Retry/thất bại không được ghi vào bộ đếm"


# ═══════════════════════ B. Mức API thật ═══════════════════════

@pytest.fixture(scope="module")
def ingested(e2e_client, e2e_tokens):
    s.ingest_knowledge(e2e_client, e2e_tokens["staff"])


def _generate(client, headers, description=TICKET, title="OPS06 API"):
    ticket_id = s.create_ticket(client, headers, description, title=title)
    res = client.post(
        f"/api/tickets/{ticket_id}/copilot/generate",
        json={"ticket_description": description},
        headers=headers,
    )
    assert res.status_code == 200, res.text
    return ticket_id, res.json()


def test_ops06_b01_api_hold_contract_when_budget_is_zero(
    e2e_client, e2e_tokens, e2e_pg_url, ingested, monkeypatch
):
    """TC-OPS06-12/13: chạm trần -> API trả HOLD kèm lý do, mã lý do và fallback; gói HOLD không export được."""
    monkeypatch.setenv("GEMINI_MAX_MONTHLY_CALLS", "0")
    staff = e2e_tokens["staff"]
    ticket_id, body = _generate(e2e_client, staff, title="OPS06 budget zero")

    assert body["status"] == "HOLD", body.get("status")
    assert body["hold_reason_code"] == "BUDGET_EXHAUSTED"
    assert body["hold_reason"]
    assert body["manual_fallback"]["search_keywords"]
    assert body["manual_fallback"]["response_template"]

    rows = s.sql_read(
        e2e_pg_url, "SELECT package_status, hold_reason FROM copilot_packages WHERE ticket_id = %s", (ticket_id,)
    )
    assert rows and str(rows[0][0]).upper() == "HOLD" and rows[0][1], "HOLD/lý do chưa được lưu vào DB"

    export = s.export_pdf(e2e_client, e2e_tokens["engineer"], ticket_id)
    assert export.status_code == 409, export.text  # gói HOLD chưa duyệt thì không export được


def test_ops06_b02_api_context_cap_hold_does_not_truncate(e2e_client, e2e_tokens, ingested):
    """TC-OPS06-04 (qua API): ticket 8.050 ký tự -> HOLD CONTEXT_CAP_EXCEEDED, có fallback."""
    _, body = _generate(e2e_client, e2e_tokens["staff"], description=_padded(8050), title="OPS06 long")
    assert body["status"] == "HOLD"
    assert body["hold_reason_code"] == "CONTEXT_CAP_EXCEEDED"
    assert body["manual_fallback"]["search_keywords"]

@pytest.mark.xfail(reason="CRM-106: lượt gọi thành công trên API thật không được tính vào ngân sách tháng", strict=True)
def test_ops06_b03_real_api_calls_count_toward_monthly_budget(e2e_client, e2e_tokens, ingested, monkeypatch):
    """TC-OPS06-01 (luồng thật): trần = 2, gọi generate 3 lần cho 3 ticket -> lượt 3 phải HOLD (BUDGET_EXHAUSTED).

    DỰ ĐOÁN FAIL (đã thấy khi chạy thử): luồng API thật (không truyền model_caller) không gọi
    record_llm_telemetry cho lượt thành công, nên bộ đếm tháng luôn 0 và trần không bao giờ chạm tới
    (chỉ job HOLD mới được đếm). Nếu Fail: tạo bug (OPS 06 không thực thi được ở môi trường thật).
    """
    monkeypatch.setenv("GEMINI_MAX_MONTHLY_CALLS", "2")
    staff = e2e_tokens["staff"]
    statuses = [_generate(e2e_client, staff, title=f"OPS06 monthly {i}")[1]["status"] for i in range(3)]
    print(f"[TC-OPS06-B03] status 3 lượt = {statuses}, telemetry = {telemetry.get_telemetry_summary()}")
    assert statuses[:2] == ["COMPLETED", "COMPLETED"]
    assert statuses[2] == "HOLD", f"Lượt 3 vượt trần 2 lượt/tháng nhưng vẫn là {statuses[2]}"
    assert telemetry.get_monthly_call_count() >= 2, "Lượt thành công không được ghi vào bộ đếm"


@pytest.mark.xfail(
    reason="Yêu cầu mơ hồ: CRM-95 ghi 'vào DB/telemetry'. Bộ đếm hiện lưu trong bộ nhớ tiến trình "
    "(_TELEMETRY_LOG) nên mất khi khởi động lại. Hỏi lead có cần lưu DB không.",
    strict=False,
)
def test_ops06_b04_counters_survive_process_restart():
    """TC-OPS06-10: sau khi 'khởi động lại' (xóa bộ nhớ tiến trình) bộ đếm vẫn còn."""
    telemetry.record_llm_telemetry(status="SUCCESS", ticket_id="qa-persist")
    telemetry.record_llm_telemetry(status="HOLD_BLOCKED", ticket_id="qa-persist", reason_code="BUDGET_EXHAUSTED")
    before = telemetry.get_monthly_call_count()
    telemetry._TELEMETRY_LOG.clear()  # mô phỏng backend restart: mất dữ liệu trong bộ nhớ
    assert telemetry.get_monthly_call_count() == before == 2
