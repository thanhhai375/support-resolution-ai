"""Unit tests cho CRM-95: Token/Call Budget (OPS 06), Telemetry & Manual Fallback (SUP 08)."""
import pytest
import asyncio
import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.repositories.copilot_repository import (
    get_monthly_call_count,
    get_package_call_count,
    get_telemetry_summary,
    reset_telemetry_counters,
)
from app.services.copilot_engine import run_copilot_pipeline


class TestCRM95BudgetAndFallback:
    """Kiểm thử OPS 06, Section 2 và SUP 08."""
    @pytest.fixture(autouse=True)
    def enable_ai_kill_switch_for_budget_tests(self, monkeypatch):
        monkeypatch.setattr(
            "app.services.copilot_engine.is_ai_generation_enabled",
            AsyncMock(return_value=True),
        )
    def setup_method(self):
        reset_telemetry_counters()

    def test_1_ops06_monthly_cap_blocks_third_call(self):
        """Test 1 (OPS 06): max_monthly_calls=2 -> 2 lượt đầu hợp lệ, lượt 3 chặn gọn với BUDGET_EXHAUSTED."""
        calls = []

        def mock_llm(**_kwargs):
            calls.append(1)
            return "Phản hồi kỹ thuật hợp lệ cho biến tần SN-G120."

        with (
            patch("app.services.copilot_engine.search_knowledge_passages", new=AsyncMock(return_value=[])),
            patch(
                "app.services.copilot_engine.is_ai_generation_enabled",
                new=AsyncMock(return_value=True),
            ),
        ):
            pkg1 = asyncio.run(
                run_copilot_pipeline(
                    ticket_description="Biến tần SN-G120 báo lỗi F0022",
                    ticket_id="t-1",
                    model_caller=mock_llm,
                    max_monthly_calls=2,
                )
            )
            pkg2 = asyncio.run(
                run_copilot_pipeline(
                    ticket_description="Biến tần SN-G120 báo lỗi F0022",
                    ticket_id="t-2",
                    model_caller=mock_llm,
                    max_monthly_calls=2,
                )
            )
            pkg3 = asyncio.run(
                run_copilot_pipeline(
                    ticket_description="Biến tần SN-G120 báo lỗi F0022",
                    ticket_id="t-3",
                    model_caller=mock_llm,
                    max_monthly_calls=2,
                )
            )

        assert pkg1.status == "COMPLETED"
        assert pkg2.status == "COMPLETED"
        assert len(calls) == 2  # Lượt 3 không gọi LLM

        assert pkg3.status == "HOLD"
        assert pkg3.hold_reason_code == "BUDGET_EXHAUSTED"
        assert pkg3.manual_fallback is not None
        assert len(pkg3.manual_fallback["search_keywords"]) > 0
        assert "SongNhat" in pkg3.manual_fallback["response_template"]

    def test_2_per_package_2_call_cap_blocks_third_call(self):
        """Test 2 (Section 2): Một gói gọi quá 2 lượt bị chặn ở lượt 3 với PACKAGE_CALL_CAP_EXCEEDED."""
        def mock_llm(**_kwargs):
            return "Phản hồi kỹ thuật hợp lệ."

        with patch("app.services.copilot_engine.search_knowledge_passages", new=AsyncMock(return_value=[])):
            asyncio.run(run_copilot_pipeline(ticket_description="Lỗi E001", ticket_id="pkg-cap-1", model_caller=mock_llm, max_monthly_calls=100))
            asyncio.run(run_copilot_pipeline(ticket_description="Lỗi E001", ticket_id="pkg-cap-1", model_caller=mock_llm, max_monthly_calls=100))
            pkg3 = asyncio.run(run_copilot_pipeline(ticket_description="Lỗi E001", ticket_id="pkg-cap-1", model_caller=mock_llm, max_monthly_calls=100))

        assert get_package_call_count("pkg-cap-1") >= 2
        assert pkg3.status == "HOLD"
        assert pkg3.hold_reason_code == "PACKAGE_CALL_CAP_EXCEEDED"
        assert pkg3.manual_fallback is not None

    def test_3_no_silent_truncation_over_8000_chars(self):
        """Test 3 (Section 2): Ticket > 8,000 ký tự Unicode chuyển HOLD với CONTEXT_CAP_EXCEEDED, không cắt cụt."""
        long_ticket = "Biến tần SN-G120 lỗi F0022. " + ("A" * 8050)
        called = False

        def mock_llm(**_kwargs):
            nonlocal called
            called = True
            return "Should not be called"

        with patch("app.services.copilot_engine.search_knowledge_passages", new=AsyncMock(return_value=[])):
            pkg = asyncio.run(
                run_copilot_pipeline(
                    ticket_description=long_ticket,
                    ticket_id="pkg-long",
                    model_caller=mock_llm,
                )
            )

        assert called is False
        assert pkg.status == "HOLD"
        assert pkg.hold_reason_code == "CONTEXT_CAP_EXCEEDED"
        assert pkg.manual_fallback is not None
        assert "SN-G120" in pkg.manual_fallback["search_keywords"]

    def test_4_telemetry_completeness_success_failed_and_hold(self):
        """Test 4 (Telemetry): Ghi nhận đủ SUCCESS, FAILED và HOLD_BLOCKED."""
        def failing_llm(**_kwargs):
            raise RuntimeError("Provider 500")

        with patch("app.services.copilot_engine.search_knowledge_passages", new=AsyncMock(return_value=[])):
            asyncio.run(run_copilot_pipeline(ticket_description="Lỗi E001", ticket_id="t-ok", model_caller=lambda **_k: "OK", max_monthly_calls=10))
            asyncio.run(run_copilot_pipeline(ticket_description="Lỗi E001", ticket_id="t-err", model_caller=failing_llm, max_monthly_calls=10))
            asyncio.run(run_copilot_pipeline(ticket_description="A" * 8050, ticket_id="t-hold", max_monthly_calls=10))

        summary = get_telemetry_summary()
        assert get_monthly_call_count() == 3
        assert summary["by_status"].get("SUCCESS") == 1
        assert summary["by_status"].get("FAILED") == 1
        assert summary["by_status"].get("HOLD_BLOCKED") == 1

    def test_5_hold_contract_has_required_fields_for_api(self):
        """Test 5 (API Contract): Khi chạm trần trả về đủ status='HOLD', hold_reason_code, hold_reason, manual_fallback."""
        with patch("app.services.copilot_engine.search_knowledge_passages", new=AsyncMock(return_value=[])):
            pkg = asyncio.run(
                run_copilot_pipeline(
                    ticket_description="Biến tần SD700 lỗi quá dòng",
                    ticket_id="t-api",
                    max_monthly_calls=0,
                )
            )

        dumped = pkg.model_dump()
        assert dumped["status"] == "HOLD"
        assert dumped["hold_reason_code"] == "BUDGET_EXHAUSTED"
        assert dumped["hold_reason"]
        assert isinstance(dumped["manual_fallback"], dict)
        assert "search_keywords" in dumped["manual_fallback"]
        assert "response_template" in dumped["manual_fallback"]
