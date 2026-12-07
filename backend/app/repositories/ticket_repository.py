"""Repository & lifecycle helpers for Ticket & CopilotPackage approval binding,
1-business-day expiration, automatic invalidation, and 9-state outcomes (CRM-92: REV 02/03/04/05/07).
"""
from __future__ import annotations

import hashlib
import os
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.schemas.copilot import OutcomeStatusEnum, OutcomeUpdateRequest, VALID_OUTCOME_STATUSES

DEFAULT_POLICY_VERSION = "songnhat-rfp-policy-v1.0"


def get_current_policy_version() -> str:
    """Return active authorization/export policy version for REV 02/03 binding."""
    return (os.getenv("COPILOT_POLICY_VERSION") or DEFAULT_POLICY_VERSION).strip()


def ensure_utc(value: datetime | str | None) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            return None
        value = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def add_business_days(start_dt: datetime, business_days: int = 1) -> datetime:
    """Add `business_days` (Mon-Fri, skipping Sat/Sun) preserving exact time-of-day (REV 02)."""
    current = ensure_utc(start_dt) or datetime.now(timezone.utc)
    remaining = max(0, int(business_days))
    if remaining == 0:
        # If approved on a weekend and 0 days requested, move to Monday
        while current.weekday() >= 5:
            current += timedelta(days=1)
        return current
    while remaining > 0:
        current += timedelta(days=1)
        if current.weekday() < 5:
            remaining -= 1
    return current


def compute_approval_expiry(approved_at: datetime) -> datetime:
    """Approval expires after 1 business day (REV 02)."""
    return add_business_days(approved_at, 1)


def is_approval_expired(
    approval_expires_at: datetime | str | None,
    reviewed_at: datetime | str | None = None,
    *,
    now: datetime | None = None,
) -> tuple[bool, datetime | None]:
    """Check whether an approval has passed its 1-business-day expiration window."""
    effective_now = ensure_utc(now) or datetime.now(timezone.utc)
    exp_dt = ensure_utc(approval_expires_at)
    if exp_dt is None and reviewed_at is not None:
        rev_dt = ensure_utc(reviewed_at)
        if rev_dt is not None:
            exp_dt = compute_approval_expiry(rev_dt)
    if exp_dt is None:
        return False, None
    return effective_now > exp_dt, exp_dt


def compute_text_sha256(customer_text: str) -> str:
    """Compute SHA-256 hex digest of exact sanitized customer-facing text (REV 02)."""
    return hashlib.sha256((customer_text or "").encode("utf-8")).hexdigest()


def resolve_ticket_recipient(ticket: Any) -> str | None:
    """Determine effective intended recipient from a Ticket ORM object."""
    if ticket is None:
        return None
    for attr in ("intended_recipient", "created_by", "ticket_number"):
        val = getattr(ticket, attr, None)
        if val is not None and str(val).strip():
            return str(val).strip()
    return None


def extract_source_versions(citations: Any) -> dict[str, str]:
    """Snapshot cited source versions at approval time (REV 02)."""
    versions: dict[str, str] = {}
    if not isinstance(citations, list):
        return versions
    for idx, cit in enumerate(citations):
        if not isinstance(cit, dict):
            continue
        ver = str(cit.get("revision") or cit.get("version") or "v1.0").strip()
        pid = str(cit.get("passage_id") or "").strip()
        dcode = str(cit.get("document_code") or "").strip()
        if pid:
            versions[pid] = ver
        if dcode:
            versions[dcode] = ver
        if not pid and not dcode:
            title = str(cit.get("document_title") or cit.get("document_name") or f"source_{idx}").strip()
            versions[title] = ver
    return versions


async def get_latest_package_for_ticket(
    session: AsyncSession, ticket_uuid: uuid.UUID
) -> Any:
    from models import CopilotPackage

    stmt = (
        select(CopilotPackage)
        .where(CopilotPackage.ticket_id == ticket_uuid)
        .order_by(CopilotPackage.updated_at.desc(), CopilotPackage.created_at.desc())
    )
    return (await session.execute(stmt)).scalars().first()


async def invalidate_ticket_approvals(
    session: AsyncSession,
    ticket_uuid: uuid.UUID,
    reason: str,
) -> int:
    """Automatically invalidate active APPROVED CopilotPackages on a ticket (REV 07)."""
    from models import CopilotPackage

    clean_reason = reason.strip()
    now = datetime.now(timezone.utc)
    rows = (
        await session.execute(
            select(CopilotPackage).where(CopilotPackage.ticket_id == ticket_uuid)
        )
    ).scalars().all()

    count = 0
    for pkg in rows:
        if str(pkg.approval_status or "").strip().upper() == "APPROVED":
            pkg.invalidation_reason = clean_reason
            pkg.updated_at = now
            count += 1
    return count


async def invalidate_approvals_citing_source(
    session: AsyncSession,
    source_id: str,
    reason: Optional[str] = None,
) -> int:
    """Invalidate any APPROVED CopilotPackages citing `source_id` (passage UUID or document_code)."""
    from models import CopilotPackage

    target = str(source_id or "").strip()
    if not target:
        return 0
    effective_reason = (
        reason
        or f"Phê duyệt bị vô hiệu hóa do nguồn trích dẫn '{target}' đã bị thu hồi hoặc thay thế (REV 07)."
    )
    now = datetime.now(timezone.utc)
    rows = (await session.execute(select(CopilotPackage))).scalars().all()

    count = 0
    for pkg in rows:
        if str(pkg.approval_status or "").strip().upper() != "APPROVED":
            continue
        citations = pkg.citations if isinstance(pkg.citations, list) else []
        cited = False
        for cit in citations:
            if not isinstance(cit, dict):
                continue
            for key in ("passage_id", "source_id", "id", "document_code"):
                if str(cit.get(key) or "").strip() == target:
                    cited = True
                    break
            if cited:
                break
        if cited:
            pkg.invalidation_reason = effective_reason
            pkg.updated_at = now
            count += 1
    return count


def normalize_outcome_status(raw_value: Optional[str]) -> str:
    val = (raw_value or OutcomeStatusEnum.DRAFT.value).strip().lower()
    if val in VALID_OUTCOME_STATUSES:
        return val
    return OutcomeStatusEnum.DRAFT.value


def build_outcome_transition_evidence(
    existing_evidence: Any,
    *,
    new_status: str,
    actor: str,
    timestamp: str,
    evidence_source: Optional[str] = None,
    note: Optional[str] = None,
) -> dict[str, Any]:
    """Append an immutable history entry and update latest outcome evidence metadata (REV 04)."""
    base = dict(existing_evidence) if isinstance(existing_evidence, dict) else {}
    history = list(base.get("history") or []) if isinstance(base.get("history"), list) else []

    entry: dict[str, Any] = {
        "outcome_status": new_status,
        "actor": actor,
        "timestamp": timestamp,
    }
    if evidence_source:
        entry["evidence_source"] = evidence_source
    if note:
        entry["note"] = note

    history.append(entry)
    result: dict[str, Any] = {
        "outcome_status": new_status,
        "actor": actor,
        "timestamp": timestamp,
        "evidence_source": evidence_source,
        "note": note,
        "history": history,
    }
    return result
