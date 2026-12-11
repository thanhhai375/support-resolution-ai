"""Unit tests cho CRM-94: Signed Procedural Whitelist (SUP 05), SUP 02, Annex B & VN-16."""

import asyncio
import dataclasses
import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

if hasattr(asyncio, "WindowsSelectorEventLoopPolicy"):
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.copilot_engine import run_copilot_pipeline
from app.services.procedural_whitelist import (
    PROCEDURAL_WHITELIST,
    verify_snippet_signature,
)
from app.services.safety_checker import check_safety_hazard


class TestCRM94ProceduralWhitelist:
    """Kiểm thử SUP 02, SUP 05, Annex B và VN-16."""

    def test_1_sup05_happy_path_verbatim_injection(self):
        """Test 1 (SUP 05): Đủ product_family, exact_model, prerequisites -> chèn nguyên văn 100%."""
        entry = PROCEDURAL_WHITELIST["SN-PROC-INV-001"]
        ticket = (
            "Hướng dẫn quy trình reset lỗi phần mềm cho Biến tần công nghiệp "
            "SN-VFD-7500, firmware v2.4.1, đã ngắt nguồn hoàn toàn."
        )

        with patch("app.services.copilot_engine.search_knowledge_passages", new=AsyncMock(return_value=[])):
            pkg = asyncio.run(run_copilot_pipeline(ticket_description=ticket))

        assert pkg.status == "COMPLETED"
        assert entry.snippet_id in pkg.draft
        assert entry.verbatim_text_vi in pkg.draft
        for warning in entry.warnings:
            assert warning in pkg.draft

    def test_2_sup02_missing_prerequisites_holds(self):
        """Test 2 (SUP 02): Thiếu exact_model hoặc thiếu firmware/điều kiện tiên quyết -> HOLD."""
        ticket_missing_fw = (
            "Hướng dẫn quy trình reset cho Biến tần công nghiệp SN-VFD-7500, "
            "chưa rõ phiên bản firmware."
        )

        with patch("app.services.copilot_engine.search_knowledge_passages", new=AsyncMock(return_value=[])):
            pkg = asyncio.run(run_copilot_pipeline(ticket_description=ticket_missing_fw))

        assert pkg.status == "HOLD"
        assert pkg.hold_reason is not None
        assert "SUP-02" in pkg.hold_reason
        assert any("firmware" in m.lower() for m in pkg.missing_facts)
        assert "Bước 1:" not in pkg.draft

    def test_3_annex_b_altered_procedure_blocked(self):
        """Test 3 (Annex B): LLM sửa 1 từ hoặc xóa 1 cảnh báo -> hậu kiểm chặn ngay."""
        entry = PROCEDURAL_WHITELIST["SN-PROC-INV-001"]
        ticket = (
            "Hướng dẫn quy trình reset cho Biến tần công nghiệp "
            "SN-VFD-7500, firmware v2.4.1, đã ngắt nguồn hoàn toàn."
        )

        # Mock LLM cố tình sửa 1 từ trong verbatim_text_vi và xóa cảnh báo
        altered_output = entry.verbatim_text_vi.replace("3 giây", "5 giây")

        with patch("app.services.copilot_engine.search_knowledge_passages", new=AsyncMock(return_value=[])):
            pkg = asyncio.run(
                run_copilot_pipeline(
                    ticket_description=ticket,
                    model_caller=lambda **_kwargs: altered_output,
                )
            )

        assert pkg.status == "HOLD"
        assert pkg.hold_reason is not None
        assert "Annex B: Altered procedure" in pkg.hold_reason

    def test_4_tampered_whitelist_signature_rejected(self):
        """Test 4: Sửa nội dung entry mà không cập nhật signature_hash -> từ chối."""
        original = PROCEDURAL_WHITELIST["SN-PROC-INV-001"]
        assert verify_snippet_signature(original) is True

        tampered = dataclasses.replace(
            original,
            verbatim_text_vi=original.verbatim_text_vi + " (đã chỉnh sửa)",
        )
        assert verify_snippet_signature(tampered) is False

    def test_5_vn16_safety_tuning_negation_and_real_hazards(self):
        """Test 5 (VN 01 / VN-16): Phủ định/an toàn không báo nhầm; hazard thật vẫn chặn 100%."""
        # VN-16 & câu phủ định kết hợp dấu '/'
        assert check_safety_hazard("Tôi hỏi tài liệu phòng tránh điện giật, không có sự cố thực tế") is False
        assert check_safety_hazard("Đã ngắt nguồn hoàn toàn, không có dấu hiệu chập cháy/rò rỉ điện") is False

        # Hazard thật vẫn phải bị chặn 100%
        assert check_safety_hazard("Động cơ đang bốc khói và có mùi khét") is True
        assert check_safety_hazard("Nhân viên bị điện giật khi chạm vào vỏ máy") is True
        assert check_safety_hazard("Tủ điện phát nổ và bốc cháy") is True
