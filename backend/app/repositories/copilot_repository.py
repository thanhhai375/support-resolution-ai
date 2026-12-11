"""Copilot Telemetry & Budget Repository (CRM-95 / OPS 06)."""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
import uuid

# Bộ đếm telemetry trong tiến trình (hỗ trợ cả khi db=None trong unit test)
_TELEMETRY_LOG: List[Dict[str, Any]] = []


def reset_telemetry_counters() -> None:
    """Xóa bộ đếm telemetry (dùng cho unit test)."""
    _TELEMETRY_LOG.clear()


def _current_month_key() -> str:
    now = datetime.now(timezone.utc)
    return f"{now.year:04d}-{now.month:02d}"


def record_llm_telemetry(
    db: Optional[Any] = None,
    ticket_id: Optional[Any] = None,
    status: str = "SUCCESS",
    input_tokens: int = 0,
    output_tokens: int = 0,
    reason_code: Optional[str] = None,
) -> Dict[str, Any]:
    """Ghi nhận bản ghi telemetry cho mọi lượt gọi LLM (SUCCESS, FAILED, RETRY, HOLD_BLOCKED)."""
    entry = {
        "id": str(uuid.uuid4()),
        "month": _current_month_key(),
        "ticket_id": str(ticket_id) if ticket_id is not None else None,
        "status": status,
        "input_tokens": int(input_tokens),
        "output_tokens": int(output_tokens),
        "reason_code": reason_code,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    _TELEMETRY_LOG.append(entry)
    return entry


def get_monthly_call_count(db: Optional[Any] = None) -> int:
    """Đếm tổng số lượt gọi LLM trong tháng hiện tại (bao gồm SUCCESS, FAILED, RETRY, HOLD_BLOCKED)."""
    month = _current_month_key()
    return sum(1 for item in _TELEMETRY_LOG if item.get("month") == month)


def get_package_call_count(ticket_id: Optional[Any], db: Optional[Any] = None) -> int:
    """Đếm số lượt gọi đã thực hiện cho một ticket_id / package."""
    if ticket_id is None:
        return 0
    tid_str = str(ticket_id)
    return sum(1 for item in _TELEMETRY_LOG if item.get("ticket_id") == tid_str)


def get_telemetry_summary(db: Optional[Any] = None) -> Dict[str, Any]:
    """Trả về thống kê telemetry tháng hiện tại."""
    month = _current_month_key()
    month_items = [item for item in _TELEMETRY_LOG if item.get("month") == month]
    by_status: Dict[str, int] = {}
    for item in month_items:
        st = item.get("status", "UNKNOWN")
        by_status[st] = by_status.get(st, 0) + 1
    return {
        "month": month,
        "total_calls": len(month_items),
        "by_status": by_status,
    }
