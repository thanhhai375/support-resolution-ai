"""CRM-63 / SEC-04: Deletion Ledger Service.

Xử lý yêu cầu thu hồi tài liệu / xóa dữ liệu khách hàng.
- Ghi nhận yêu cầu vào deletion_ledgers.
- Lập tức trigger invalidation qua revocation_repository.
- Đảm bảo SLA: invalidated_at <= sla_deadline_at (trong vòng 5 phút).
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

logger = logging.getLogger(__name__)

INVALIDATION_SLA = timedelta(minutes=5)


# ---------------------------------------------------------------------------
# In-memory ledger store (fallback khi không có DB / cho unit tests)
# ---------------------------------------------------------------------------
_LEDGER_STORE: dict[str, dict] = {}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _make_entry(
    entity_type: str,
    entity_id: str,
    action: str,
    reason: str,
    requested_by: str,
    audit_metadata: Optional[dict] = None,
) -> dict:
    """Tạo bản ghi deletion ledger entry."""
    _VALID_TYPES = {"DOCUMENT", "KNOWLEDGE_PASSAGE", "CUSTOMER_DATA", "TICKET"}
    _VALID_ACTIONS = {"WITHDRAW", "DELETE_REQUEST", "TOMBSTONE"}

    if entity_type not in _VALID_TYPES:
        raise ValueError(f"entity_type phải là một trong: {_VALID_TYPES}")
    if action not in _VALID_ACTIONS:
        raise ValueError(f"action phải là một trong: {_VALID_ACTIONS}")

    now = _now()
    entry_id = str(uuid.uuid4())
    entry = {
        "id": entry_id,
        "entity_type": entity_type,
        "entity_id": entity_id,
        "action": action,
        "reason": reason,
        "requested_by": requested_by,
        "requested_at": now.isoformat(),
        "sla_deadline_at": (now + INVALIDATION_SLA).isoformat(),
        "invalidated_at": None,
        "status": "PENDING",
        "audit_metadata": audit_metadata or {},
    }
    _LEDGER_STORE[entry_id] = entry
    return entry


def request_deletion(
    entity_type: str,
    entity_id: str,
    action: str,
    reason: str,
    requested_by: str,
    audit_metadata: Optional[dict] = None,
) -> dict:
    """Ghi nhận yêu cầu thu hồi/xóa và lập tức thực hiện invalidation.

    Returns:
        dict với các trường của deletion ledger, bao gồm id, status,
        invalidated_at và sla_met.
    """
    from app.repositories import revocation_repository  # noqa: avoid circular

    # 1. Tạo bản ghi ledger
    entry = _make_entry(entity_type, entity_id, action, reason, requested_by, audit_metadata)

    # 2. Lập tức invalidate nguồn
    try:
        revocation_repository.revoke_source(
            source_id=entity_id,
            reason=f"[{action}] {reason} (by {requested_by})",
        )
        logger.info(
            "Đã revoke source %s (%s) theo yêu cầu %s",
            entity_id,
            entity_type,
            entry["id"],
        )
    except Exception as exc:
        logger.warning("Không thể revoke source %s: %s", entity_id, exc)

    # 3. Đánh dấu invalidated
    invalidated_at = _now()
    _LEDGER_STORE[entry["id"]]["invalidated_at"] = invalidated_at.isoformat()
    _LEDGER_STORE[entry["id"]]["status"] = "COMPLETED"
    entry["invalidated_at"] = invalidated_at.isoformat()
    entry["status"] = "COMPLETED"

    # 4. Kiểm tra SLA
    sla_deadline = datetime.fromisoformat(entry["sla_deadline_at"])
    sla_met = invalidated_at <= sla_deadline
    entry["sla_met"] = sla_met
    if not sla_met:
        logger.error(
            "SLA BREACH: deletion_ledger %s — invalidated_at %s vượt sla_deadline_at %s",
            entry["id"],
            invalidated_at.isoformat(),
            entry["sla_deadline_at"],
        )
    else:
        logger.info(
            "SLA OK: deletion_ledger %s invalidated trong %s",
            entry["id"],
            invalidated_at - datetime.fromisoformat(entry["requested_at"]),
        )

    return entry


def get_ledger_entry(entry_id: str) -> Optional[dict]:
    """Tra cứu bản ghi deletion ledger theo ID."""
    return _LEDGER_STORE.get(entry_id)


def list_ledger_entries(
    entity_type: Optional[str] = None,
    status: Optional[str] = None,
    limit: int = 100,
) -> list[dict]:
    """Liệt kê các bản ghi deletion ledger với tùy chọn lọc."""
    results = list(_LEDGER_STORE.values())
    if entity_type:
        results = [e for e in results if e["entity_type"] == entity_type]
    if status:
        results = [e for e in results if e["status"] == status]
    # Sắp xếp theo thời gian mới nhất
    results.sort(key=lambda e: e["requested_at"], reverse=True)
    return results[:limit]


def reset_ledger() -> None:
    """Xóa toàn bộ in-memory ledger (dành cho test teardown)."""
    _LEDGER_STORE.clear()


# ---------------------------------------------------------------------------
# SQLAlchemy async helpers (dành cho production DB)
# ---------------------------------------------------------------------------

async def db_request_deletion(
    db: Any,
    entity_type: str,
    entity_id: str,
    action: str,
    reason: str,
    requested_by: str,
    audit_metadata: Optional[dict] = None,
) -> Any:
    """Phiên bản async ghi vào DB thật (PostgreSQL).

    Trả về ORM object DeletionLedger đã flush.
    """
    try:
        try:
            from models import DeletionLedger
        except ImportError:
            from backend.models import DeletionLedger

        from app.repositories import revocation_repository

        now = _now()
        ledger = DeletionLedger(
            entity_type=entity_type,
            entity_id=entity_id,
            action=action,
            reason=reason,
            requested_by=requested_by,
            requested_at=now,
            status="PENDING",
            audit_metadata=audit_metadata or {},
        )
        db.add(ledger)
        await db.flush()

        # Lập tức invalidate
        revocation_repository.revoke_source(
            source_id=entity_id,
            reason=f"[{action}] {reason} (by {requested_by})",
        )
        try:
            from app.repositories import ticket_repository

            await ticket_repository.invalidate_approvals_citing_source(
                db,
                entity_id,
                f"Phê duyệt bị vô hiệu hóa do nguồn trích dẫn '{entity_id}' bị {action}: {reason} (REV 07).",
            )
        except Exception as inv_exc:
            logger.debug("Không thể tự động invalidate gói phê duyệt cho %s: %s", entity_id, inv_exc)

        invalidated_at = _now()
        ledger.invalidated_at = invalidated_at
        ledger.status = "COMPLETED"
        await db.flush()
        await db.commit()

        return ledger
    except Exception as exc:
        logger.error("db_request_deletion thất bại: %s", exc)
        raise
