"""Repository & lifecycle helpers for Ticket & CopilotPackage approval binding,
1-business-day expiration, automatic invalidation, and 9-state outcomes (CRM-92: REV 02/03/04/05/07).
"""
from __future__ import annotations

import hashlib
import inspect
import os
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.schemas.copilot import OutcomeStatusEnum, OutcomeUpdateRequest, VALID_OUTCOME_STATUSES

DEFAULT_POLICY_VERSION = "songnhat-rfp-policy-v1.0"

FORBIDDEN_SOURCE_STATUSES = frozenset(
    {"withdrawn", "revoked", "draft", "unapproved", "restricted"}
)
SUPERSEDED_SOURCE_STATUSES = frozenset({"superseded"})
NON_EXPORTABLE_SOURCE_STATUSES = FORBIDDEN_SOURCE_STATUSES | SUPERSEDED_SOURCE_STATUSES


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
    """Add `business_days` (Mon-Fri, skipping Sat/Sun) preserving exact time-of-day (REV 02).

    Evaluates weekday boundaries in `start_dt`'s timezone when provided (e.g. Asia/Ho_Chi_Minh +07:00),
    falling back to UTC for naive timestamps, and normalizes the returned instant to UTC.
    """
    if start_dt is None:
        local_dt = datetime.now(timezone.utc)
    elif isinstance(start_dt, str):
        cleaned = start_dt.strip()
        parsed = datetime.fromisoformat(cleaned.replace("Z", "+00:00")) if cleaned else datetime.now(timezone.utc)
        local_dt = parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)
    elif start_dt.tzinfo is None:
        local_dt = start_dt.replace(tzinfo=timezone.utc)
    else:
        local_dt = start_dt

    current = local_dt
    remaining = max(0, int(business_days))
    if remaining == 0:
        # If approved on a weekend and 0 days requested, move to Monday
        while current.weekday() >= 5:
            current += timedelta(days=1)
        return current.astimezone(timezone.utc)
    while remaining > 0:
        current += timedelta(days=1)
        if current.weekday() < 5:
            remaining -= 1
    return current.astimezone(timezone.utc)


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


def get_passage_status(kp: Any) -> str:
    """Return normalized lifecycle status for a KnowledgePassage ORM object."""
    meta = getattr(kp, "passage_metadata", None)
    if not isinstance(meta, dict):
        meta = {}
    raw_status = meta.get("status") or meta.get("effective_status")
    if raw_status is not None and str(raw_status).strip():
        return str(raw_status).strip().lower()
    return "current" if bool(getattr(kp, "is_approved", False)) else "draft"


def get_passage_version_signature(kp: Any) -> str:
    """Canonical version/revision fingerprint for a KnowledgePassage (REV 02 / REV 07)."""
    meta = getattr(kp, "passage_metadata", None)
    if not isinstance(meta, dict):
        meta = {}
    version = str(meta.get("version") or meta.get("doc_version") or "").strip()
    revision = str(meta.get("revision") or "").strip()
    if version and revision and revision != version:
        return f"{version} (rev {revision})"
    return revision or version or "v1.0"


def _citation_version_signature(cit: dict[str, Any]) -> str:
    version = str(cit.get("version") or cit.get("doc_version") or "").strip()
    revision = str(cit.get("revision") or "").strip()
    if version and revision and revision != version:
        return f"{version} (rev {revision})"
    return revision or version or "v1.0"


def extract_source_versions(citations: Any) -> dict[str, str]:
    """Snapshot cited source versions/revisions at approval time (REV 02)."""
    versions: dict[str, str] = {}
    if not isinstance(citations, list):
        return versions
    for idx, cit in enumerate(citations):
        if not isinstance(cit, dict):
            continue
        ver = _citation_version_signature(cit)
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


def _extract_supersession_ref(meta: dict[str, Any]) -> Optional[str]:
    for key in ("supersession_ref", "superseded_by", "supersession_link"):
        val = meta.get(key)
        if val is not None and str(val).strip():
            return str(val).strip()
    return None


def normalize_citation_dict(cit: dict[str, Any], kp: Any = None) -> dict[str, Any]:
    """Ensure citation dict has consistent version/revision and live status/supersession_ref (CRM-136)."""
    updated = dict(cit)
    meta = kp.passage_metadata if (kp is not None and isinstance(getattr(kp, "passage_metadata", None), dict)) else {}

    version = str(updated.get("version") or updated.get("doc_version") or "").strip()
    revision = str(updated.get("revision") or "").strip()

    if kp is not None:
        live_version = str(meta.get("version") or meta.get("doc_version") or getattr(kp, "version", "") or "").strip()
        live_revision = str(meta.get("revision") or meta.get("revision_label") or "").strip()
        if not version and live_version:
            version = live_version
        if not revision and live_revision:
            revision = live_revision
        live_status = get_passage_status(kp)
        if live_status:
            updated["status"] = live_status
        sup_ref = _extract_supersession_ref(meta)
        if sup_ref and not str(updated.get("supersession_ref") or "").strip():
            updated["supersession_ref"] = sup_ref
        for meta_key, cit_key in (
            ("deep_link", "deep_link"),
            ("source_url", "deep_link"),
            ("stable_ref", "stable_ref"),
            ("effective_date", "effective_date"),
        ):
            val = meta.get(meta_key)
            if val and not str(updated.get(cit_key) or "").strip():
                updated[cit_key] = str(val).strip()

    if version and not revision:
        revision = version
    elif revision and not version:
        version = revision
    elif not version and not revision:
        version = "v1.0"
        revision = "v1.0"

    updated["version"] = version
    updated["revision"] = revision
    if not str(updated.get("status") or "").strip():
        updated["status"] = "current"
    return updated


def _build_citation_from_passage(base_cit: dict[str, Any], kp: Any) -> dict[str, Any]:
    """Refresh a citation dict from a live approved KnowledgePassage row (CRM-114 / CRM-136)."""
    meta = kp.passage_metadata if isinstance(getattr(kp, "passage_metadata", None), dict) else {}
    live_status = get_passage_status(kp)
    live_version = str(meta.get("version") or meta.get("doc_version") or getattr(kp, "version", "v1.0")).strip()
    live_revision = str(meta.get("revision") or meta.get("revision_label") or "").strip() or live_version

    updated = dict(base_cit)
    updated["passage_id"] = str(kp.id)
    updated["document_name"] = kp.document_name
    updated["document_title"] = kp.document_name
    if kp.document_code:
        updated["document_code"] = kp.document_code
    if kp.section_name is not None:
        updated["section_name"] = kp.section_name
    if kp.section_number is not None:
        updated["section_number"] = kp.section_number
    section_label = " - ".join(p for p in (kp.section_number, kp.section_name) if p)
    if section_label:
        updated["section"] = section_label
    if kp.page_number is not None:
        updated["page_number"] = kp.page_number
    updated["passage_content"] = kp.passage_content
    updated["content_snippet"] = kp.passage_content
    updated["version"] = live_version or "v1.0"
    updated["revision"] = live_revision or updated["version"]
    updated["status"] = live_status
    sup_ref = _extract_supersession_ref(meta)
    if sup_ref:
        updated["supersession_ref"] = sup_ref
    else:
        updated.pop("supersession_ref", None)
    for meta_key, cit_key in (
        ("deep_link", "deep_link"),
        ("source_url", "deep_link"),
        ("stable_ref", "stable_ref"),
        ("effective_date", "effective_date"),
    ):
        val = meta.get(meta_key)
        if val and not str(updated.get(cit_key) or "").strip():
            updated[cit_key] = str(val).strip()
    return updated


async def sync_citations_and_source_versions(
    session: AsyncSession,
    raw_citations: Any,
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Sync package citations & source_versions against current active DB passages on approve/re-approve (CRM-114)."""
    from models import KnowledgePassage
    from app.repositories import revocation_repository

    if not isinstance(raw_citations, list):
        return [], {}

    passage_uuids: list[uuid.UUID] = []
    doc_codes: list[str] = []
    for cit in raw_citations:
        if not isinstance(cit, dict):
            continue
        pid = str(cit.get("passage_id") or cit.get("id") or "").strip()
        if pid:
            try:
                passage_uuids.append(uuid.UUID(pid))
            except ValueError:
                pass
        dcode = str(cit.get("document_code") or "").strip()
        if dcode and dcode not in doc_codes:
            doc_codes.append(dcode)

    by_id: dict[str, Any] = {}
    if passage_uuids:
        rows = (
            await session.execute(
                select(KnowledgePassage).where(KnowledgePassage.id.in_(passage_uuids))
            )
        ).scalars().all()
        for kp in rows:
            by_id[str(kp.id)] = kp
            if kp.document_code and kp.document_code not in doc_codes:
                doc_codes.append(kp.document_code)

    active_by_doc_code: dict[str, Any] = {}
    if doc_codes:
        doc_rows = (
            await session.execute(
                select(KnowledgePassage)
                .where(KnowledgePassage.document_code.in_(doc_codes))
                .order_by(KnowledgePassage.updated_at.desc(), KnowledgePassage.created_at.desc())
            )
        ).scalars().all()
        for kp in doc_rows:
            if not kp.document_code or kp.document_code in active_by_doc_code:
                continue
            kp_status = get_passage_status(kp)
            if not kp.is_approved or kp_status in NON_EXPORTABLE_SOURCE_STATUSES:
                continue
            try:
                if revocation_repository.is_source_revoked(str(kp.id)) or revocation_repository.is_source_revoked(kp.document_code):
                    continue
            except revocation_repository.RevocationStoreUnavailableError:
                pass
            active_by_doc_code[kp.document_code] = kp

    synced_citations: list[dict[str, Any]] = []
    synced_versions: dict[str, str] = {}
    seen_ids: set[str] = set()

    for idx, cit in enumerate(raw_citations):
        if not isinstance(cit, dict):
            continue
        pid = str(cit.get("passage_id") or cit.get("id") or "").strip()
        dcode = str(cit.get("document_code") or "").strip()
        kp = by_id.get(pid) if pid else None

        if kp is not None:
            kp_status = get_passage_status(kp)
            kp_doc_code = (kp.document_code or dcode or "").strip()
            is_revoked = False
            try:
                is_revoked = revocation_repository.is_source_revoked(str(kp.id)) or (
                    bool(kp_doc_code) and revocation_repository.is_source_revoked(kp_doc_code)
                )
            except revocation_repository.RevocationStoreUnavailableError:
                is_revoked = False

            if not kp.is_approved or kp_status in NON_EXPORTABLE_SOURCE_STATUSES or is_revoked:
                replacement = active_by_doc_code.get(kp_doc_code) if kp_doc_code else None
                if replacement is None or str(replacement.id) == str(kp.id):
                    # Stale/superseded/unapproved passage with no active replacement -> drop citation
                    continue
                kp = replacement

            if str(kp.id) in seen_ids:
                continue
            seen_ids.add(str(kp.id))
            refreshed = _build_citation_from_passage(cit, kp)
            synced_citations.append(refreshed)
            sig = get_passage_version_signature(kp)
            synced_versions[str(kp.id)] = sig
            if kp.document_code:
                synced_versions[kp.document_code] = sig
            continue

        if dcode and dcode in active_by_doc_code:
            kp = active_by_doc_code[dcode]
            if str(kp.id) in seen_ids:
                continue
            seen_ids.add(str(kp.id))
            refreshed = _build_citation_from_passage(cit, kp)
            synced_citations.append(refreshed)
            sig = get_passage_version_signature(kp)
            synced_versions[str(kp.id)] = sig
            synced_versions[dcode] = sig
            continue

        # Fallback for citations without a matching DB row (e.g. standalone unit tests)
        cit_status = str(cit.get("status") or "current").strip().lower()
        if cit_status in NON_EXPORTABLE_SOURCE_STATUSES:
            continue
        synced_citations.append(dict(cit))
        ver = _citation_version_signature(cit)
        if pid:
            synced_versions[pid] = ver
        if dcode:
            synced_versions[dcode] = ver
        if not pid and not dcode:
            title = str(cit.get("document_title") or cit.get("document_name") or f"source_{idx}").strip()
            synced_versions[title] = ver

    return synced_citations, synced_versions


async def inspect_live_source_integrity(
    session: AsyncSession,
    citations: Any,
    locked_source_versions: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Compare cited passages & locked source_versions against live PostgreSQL knowledge_passages (CRM-114 / REV 07).

    Returns a dict with:
      - `forbidden_403`: optional error message when a cited passage was unapproved/withdrawn/revoked/restricted
      - `drifted_sources`: list[str] describing every source whose version/revision changed or became superseded
      - `extra_source_ids`: list[str] of live `document_code`s discovered from DB passages
    """
    from models import KnowledgePassage

    locked = locked_source_versions if isinstance(locked_source_versions, dict) else {}
    raw_citations = citations if isinstance(citations, list) else []

    passage_uuids: list[uuid.UUID] = []
    doc_codes_without_uuid: list[str] = []
    for cit in raw_citations:
        if not isinstance(cit, dict):
            continue
        has_uuid = False
        for key in ("passage_id", "source_id", "id"):
            val = str(cit.get(key) or "").strip()
            if val:
                try:
                    u = uuid.UUID(val)
                    if u not in passage_uuids:
                        passage_uuids.append(u)
                    has_uuid = True
                except ValueError:
                    pass
        dcode = str(cit.get("document_code") or "").strip()
        if dcode and not has_uuid and dcode not in doc_codes_without_uuid:
            doc_codes_without_uuid.append(dcode)

    # Also inspect any UUID or document_code present in locked_source_versions
    for sid in locked.keys():
        sid_str = str(sid or "").strip()
        if not sid_str:
            continue
        try:
            u = uuid.UUID(sid_str)
            if u not in passage_uuids:
                passage_uuids.append(u)
        except ValueError:
            if sid_str not in doc_codes_without_uuid:
                doc_codes_without_uuid.append(sid_str)

    forbidden_403: Optional[str] = None
    drifted_sources: list[str] = []
    extra_source_ids: list[str] = []
    superseded_sources: list[dict[str, Any]] = []
    superseded_seen: set[str] = set()
    live_passages_by_id: dict[str, Any] = {}
    checked_doc_codes: set[str] = set()

    def _record_superseded_kp(kp_obj: Any) -> None:
        kp_id_str = str(kp_obj.id)
        if kp_id_str in superseded_seen:
            return
        superseded_seen.add(kp_id_str)
        meta = kp_obj.passage_metadata if isinstance(getattr(kp_obj, "passage_metadata", None), dict) else {}
        ver = str(meta.get("version") or meta.get("doc_version") or getattr(kp_obj, "version", "v1.0")).strip() or "v1.0"
        rev = str(meta.get("revision") or meta.get("revision_label") or "").strip() or ver
        superseded_sources.append(
            {
                "passage_id": kp_id_str,
                "document_code": kp_obj.document_code,
                "document_title": kp_obj.document_name,
                "version": ver,
                "revision": rev,
                "status": "superseded",
                "supersession_ref": _extract_supersession_ref(meta),
                "supersession_reason": str(meta.get("supersession_reason") or "").strip() or None,
            }
        )

    if passage_uuids:
        kp_rows = (
            await session.execute(
                select(KnowledgePassage).where(KnowledgePassage.id.in_(passage_uuids))
            )
        ).scalars().all()
        found_ids = {str(kp.id) for kp in kp_rows}
        for u in passage_uuids:
            if str(u) not in found_ids and str(u) in locked:
                drifted_sources.append(f"'{u}' (nguồn đã bị xóa khỏi kho tri thức)")

        for kp in kp_rows:
            live_passages_by_id[str(kp.id)] = kp
            if kp.document_code:
                checked_doc_codes.add(kp.document_code)
                if kp.document_code not in extra_source_ids:
                    extra_source_ids.append(kp.document_code)
            kp_status = get_passage_status(kp)
            label = kp.document_code or str(kp.id)
            if kp_status in SUPERSEDED_SOURCE_STATUSES:
                _record_superseded_kp(kp)
            if not kp.is_approved:
                if forbidden_403 is None:
                    forbidden_403 = f"Knowledge passage '{kp.id}' is no longer approved for export"
                continue
            if kp_status in FORBIDDEN_SOURCE_STATUSES:
                if forbidden_403 is None:
                    forbidden_403 = f"Knowledge passage '{kp.id}' has status '{kp_status}' and cannot be exported"
                continue
            if kp_status in SUPERSEDED_SOURCE_STATUSES:
                drifted_sources.append(f"'{label}' (status='superseded')")
                continue

            expected_ver = locked.get(str(kp.id)) or (
                locked.get(kp.document_code) if kp.document_code else None
            )
            live_sig = get_passage_version_signature(kp)
            if expected_ver and str(expected_ver).strip() != live_sig:
                drifted_sources.append(f"'{label}' ('{expected_ver}' -> '{live_sig}')")

    remaining_doc_codes = [dc for dc in doc_codes_without_uuid if dc not in checked_doc_codes]
    if remaining_doc_codes:
        doc_rows = (
            await session.execute(
                select(KnowledgePassage)
                .where(KnowledgePassage.document_code.in_(remaining_doc_codes))
                .order_by(KnowledgePassage.updated_at.desc(), KnowledgePassage.created_at.desc())
            )
        ).scalars().all()
        latest_by_code: dict[str, Any] = {}
        for kp in doc_rows:
            if kp.document_code and kp.document_code not in latest_by_code:
                latest_by_code[kp.document_code] = kp
        for dcode, kp in latest_by_code.items():
            live_passages_by_id[str(kp.id)] = kp
            kp_status = get_passage_status(kp)
            if kp_status in SUPERSEDED_SOURCE_STATUSES:
                _record_superseded_kp(kp)
            if not kp.is_approved:
                if forbidden_403 is None:
                    forbidden_403 = f"Knowledge passage '{dcode}' is no longer approved for export"
                continue
            if kp_status in FORBIDDEN_SOURCE_STATUSES:
                if forbidden_403 is None:
                    forbidden_403 = f"Knowledge passage '{dcode}' has status '{kp_status}' and cannot be exported"
                continue
            if kp_status in SUPERSEDED_SOURCE_STATUSES:
                drifted_sources.append(f"'{dcode}' (status='superseded')")
                continue
            expected_ver = locked.get(dcode)
            live_sig = get_passage_version_signature(kp)
            if expected_ver and str(expected_ver).strip() != live_sig:
                drifted_sources.append(f"'{dcode}' ('{expected_ver}' -> '{live_sig}')")

    # Also capture citations that explicitly carry status='superseded' when not backed by a DB row
    for cit in raw_citations:
        if not isinstance(cit, dict):
            continue
        if str(cit.get("status") or "").strip().lower() == "superseded":
            pid = str(cit.get("passage_id") or cit.get("id") or cit.get("document_code") or "").strip()
            if pid and pid in superseded_seen:
                continue
            if pid:
                superseded_seen.add(pid)
            ver = str(cit.get("version") or cit.get("revision") or "v1.0").strip()
            rev = str(cit.get("revision") or ver).strip()
            superseded_sources.append(
                {
                    "passage_id": cit.get("passage_id") or cit.get("id"),
                    "document_code": cit.get("document_code"),
                    "document_title": cit.get("document_title") or cit.get("document_name"),
                    "version": ver,
                    "revision": rev,
                    "status": "superseded",
                    "supersession_ref": cit.get("supersession_ref"),
                    "supersession_reason": None,
                }
            )

    return {
        "forbidden_403": forbidden_403,
        "drifted_sources": drifted_sources,
        "extra_source_ids": extra_source_ids,
        "superseded_sources": superseded_sources,
        "live_passages_by_id": live_passages_by_id,
    }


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


# =============================================================================
# CRM-117 / DAT 07 & SUP 06: RECIPIENT-DISCLOSABLE TICKET CONTEXT QUERIES
# =============================================================================
_DISCLOSABLE_VISIBILITIES = {"public", "customer", "external", "recipient_disclosable"}


def is_note_recipient_disclosable(note: Any) -> bool:
    """Return True ONLY when a note/comment is explicitly marked safe for customer disclosure (DAT 07)."""
    if note is None:
        return False
    if isinstance(note, str):
        # Raw string notes attached via internal_notes are never recipient-disclosable
        return False
    if isinstance(note, dict):
        vis = str(note.get("visibility") or "internal").strip().lower()
        explicit_flag = note.get("is_recipient_disclosable")
        if explicit_flag is None:
            explicit_flag = note.get("recipient_disclosable")
        if vis == "internal" or vis not in _DISCLOSABLE_VISIBILITIES:
            return False
        return bool(explicit_flag is True or vis == "recipient_disclosable")

    vis_attr = str(getattr(note, "visibility", None) or "internal").strip().lower()
    flag_attr = getattr(note, "is_recipient_disclosable", False)
    if vis_attr == "internal" or vis_attr not in _DISCLOSABLE_VISIBILITIES:
        return False
    return bool(flag_attr is True)


def extract_note_content(note: Any) -> str:
    if note is None:
        return ""
    if isinstance(note, str):
        return note.strip()
    if isinstance(note, dict):
        return str(note.get("content") or note.get("text") or note.get("note") or "").strip()
    return str(getattr(note, "content", None) or "").strip()


async def fetch_ticket_context_for_copilot(
    db: Any,
    ticket_id: Any,
) -> dict[str, Any]:
    """Load Ticket and partitioned TicketNote records (sync or async session) for DAT 07 & SUP 06."""
    empty: dict[str, Any] = {
        "ticket": None,
        "ticket_uuid": None,
        "ticket_number": None,
        "product_id": None,
        "serial_number": None,
        "firmware_version": None,
        "intended_recipient": None,
        "internal_notes": [],
        "disclosable_notes": [],
        "approved_commercial_decision": None,
    }
    if db is None or ticket_id is None or not hasattr(db, "execute"):
        return empty

    try:
        try:
            from models import Ticket, TicketNote
        except ImportError:
            from backend.models import Ticket, TicketNote

        parsed_tid: Optional[uuid.UUID] = None
        if isinstance(ticket_id, uuid.UUID):
            parsed_tid = ticket_id
        elif isinstance(ticket_id, int):
            parsed_tid = uuid.UUID(int=ticket_id)
        else:
            try:
                parsed_tid = uuid.UUID(str(ticket_id))
            except ValueError:
                parsed_tid = None

        if parsed_tid is not None:
            t_stmt = select(Ticket).where(Ticket.id == parsed_tid)
        else:
            t_stmt = select(Ticket).where(Ticket.ticket_number == str(ticket_id))

        t_res = db.execute(t_stmt)
        if inspect.isawaitable(t_res):
            t_res = await t_res
        ticket = t_res.scalars().first() if hasattr(t_res, "scalars") else None
        if ticket is None:
            return empty

        internal_notes: list[str] = []
        disclosable_notes: list[str] = []

        raw_ticket_internal = getattr(ticket, "internal_notes", None)
        if isinstance(raw_ticket_internal, str) and raw_ticket_internal.strip():
            internal_notes.append(raw_ticket_internal.strip())
        elif isinstance(raw_ticket_internal, (list, tuple)):
            for item in raw_ticket_internal:
                txt = extract_note_content(item)
                if txt:
                    internal_notes.append(txt)

        try:
            n_stmt = (
                select(TicketNote)
                .where(TicketNote.ticket_id == ticket.id)
                .order_by(TicketNote.created_at.asc())
            )
            n_res = db.execute(n_stmt)
            if inspect.isawaitable(n_res):
                n_res = await n_res
            note_rows = list(n_res.scalars().all()) if hasattr(n_res, "scalars") else []
            for note_obj in note_rows:
                txt = extract_note_content(note_obj)
                if not txt:
                    continue
                if is_note_recipient_disclosable(note_obj):
                    disclosable_notes.append(txt)
                else:
                    internal_notes.append(txt)
        except Exception:
            # Graceful fallback if unit-test schema did not create ticket_notes table
            pass

        raw_decision = getattr(ticket, "approved_commercial_decision", None)
        if not isinstance(raw_decision, dict):
            raw_decision = None

        return {
            "ticket": ticket,
            "ticket_uuid": getattr(ticket, "id", None),
            "ticket_number": getattr(ticket, "ticket_number", None),
            "product_id": getattr(ticket, "product_id", None),
            "serial_number": getattr(ticket, "serial_number", None),
            "firmware_version": getattr(ticket, "firmware_version", None),
            "intended_recipient": resolve_ticket_recipient(ticket),
            "internal_notes": internal_notes,
            "disclosable_notes": disclosable_notes,
            "approved_commercial_decision": raw_decision,
        }
    except Exception:
        return empty


# ---------------------------------------------------------------------------
# CRM-115: RFP Dashboard Summary Aggregation (DAT 02/08, REV 02/05, OPS 02/06)
# ---------------------------------------------------------------------------

DEFAULT_PASSAGE_CAP = 300
DEFAULT_MONTHLY_PACKAGE_CAP = 800
DEFAULT_MONTHLY_CALL_CAP = 1600
DEFAULT_MONTHLY_COST_CAP_VND = 800_000.0
_INACTIVE_PASSAGE_STATUSES = frozenset(
    {"withdrawn", "revoked", "superseded", "draft", "unapproved", "restricted"}
)
_PRIORITY_WEIGHT = {
    "CRITICAL": 0,
    "HIGH": 1,
    "MEDIUM": 2,
    "LOW": 3,
}


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not str(raw).strip():
        return default
    try:
        return max(0, int(str(raw).strip()))
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not str(raw).strip():
        return default
    try:
        return max(0.0, float(str(raw).strip()))
    except ValueError:
        return default


async def _resolve_ai_generation_enabled(session: Optional[AsyncSession] = None) -> bool:
    """Read live AI generation kill-switch state (CRM-116 / CRM-119 / SEC 08).

    Resolution order (works seamlessly before and after CRM-119 is merged):
      1. `await app.services.copilot_engine.is_ai_generation_enabled(session)` (canonical CRM-119 API).
      2. Real `system_controls` table (`control_key = 'ai_generation_enabled'`, `is_enabled` BOOLEAN from CRM-116).
      3. Fallback to `AI_GENERATION_ENABLED` env var (defaults to True).
    """
    import inspect

    if session is not None:
        try:
            from app.services import copilot_engine

            helper = getattr(copilot_engine, "is_ai_generation_enabled", None)
            if callable(helper):
                result = helper(session)
                if inspect.isawaitable(result):
                    result = await result
                if result is not None:
                    return bool(result)
        except Exception:
            pass

        try:
            if await _table_exists(session, "system_controls"):
                from models import SystemControl

                row = (
                    await session.execute(
                        select(SystemControl.is_enabled)
                        .where(SystemControl.control_key == "ai_generation_enabled")
                        .limit(1)
                    )
                ).first()
                if row is not None and row[0] is not None:
                    return bool(row[0])
        except Exception:
            pass

    raw = os.getenv("AI_GENERATION_ENABLED")
    if raw is None or not str(raw).strip():
        return True
    return str(raw).strip().lower() not in {"0", "false", "no", "off", "disabled"}


def compute_p95_latency_ms(values: list[float]) -> Optional[float]:
    """Compute nearest-rank 95th percentile latency in milliseconds; None when no samples exist."""
    cleaned = sorted(float(v) for v in values if v is not None and float(v) >= 0.0)
    if not cleaned:
        return None
    import math

    idx = max(0, min(len(cleaned) - 1, math.ceil(0.95 * len(cleaned)) - 1))
    return round(cleaned[idx], 2)


def is_batch_fresh(
    latest_batch_at: datetime | str | None,
    *,
    now: Optional[datetime] = None,
    max_business_days: int = 2,
) -> bool:
    """Return True when the latest ingestion batch is within `max_business_days` (DAT 08 <= 2 business days)."""
    batch_dt = ensure_utc(latest_batch_at)
    if batch_dt is None:
        return False
    effective_now = ensure_utc(now) or datetime.now(timezone.utc)
    deadline = add_business_days(batch_dt, max_business_days)
    return effective_now <= deadline


async def _table_exists(session: AsyncSession, table_name: str) -> bool:
    """Check table existence safely across PostgreSQL and SQLite without aborting transactions."""
    from sqlalchemy import text

    bind = session.get_bind()
    dialect_name = getattr(getattr(bind, "dialect", None), "name", "") if bind is not None else ""
    if dialect_name == "postgresql":
        res = await session.execute(
            text(
                "SELECT EXISTS ("
                "  SELECT 1 FROM information_schema.tables "
                "  WHERE table_schema = 'public' AND table_name = :tname"
                ")"
            ),
            {"tname": table_name},
        )
        return bool(res.scalar())
    if dialect_name == "sqlite":
        res = await session.execute(
            text("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = :tname LIMIT 1"),
            {"tname": table_name},
        )
        return res.scalar() is not None
    return False


async def _fetch_latest_batch_metrics(session: AsyncSession) -> dict[str, Any]:
    """Query `run_ingestion_batches` if present in PostgreSQL/SQLite; safe defaults when absent or empty."""
    from sqlalchemy import text

    result: dict[str, Any] = {
        "latest_batch_at": None,
        "last_batch_accepted": 0,
        "last_batch_quarantined": 0,
        "new_in_latest_batch": 0,
    }
    if not await _table_exists(session, "run_ingestion_batches"):
        return result

    latest_row = (
        await session.execute(
            text(
                "SELECT source_file, finished_at, started_at, created_at, "
                "accepted_rows, quarantined_rows, inserted_rows "
                "FROM run_ingestion_batches "
                "WHERE LOWER(COALESCE(import_type, '')) != 'tombstone' "
                "ORDER BY COALESCE(finished_at, started_at, created_at) DESC, created_at DESC "
                "LIMIT 1"
            )
        )
    ).mappings().first()

    if latest_row is not None:
        ts = latest_row.get("finished_at") or latest_row.get("started_at") or latest_row.get("created_at")
        result["latest_batch_at"] = ensure_utc(ts)
        result["last_batch_accepted"] = int(latest_row.get("accepted_rows") or 0)
        result["last_batch_quarantined"] = int(latest_row.get("quarantined_rows") or 0)

    cases_row = (
        await session.execute(
            text(
                "SELECT accepted_rows, inserted_rows "
                "FROM run_ingestion_batches "
                "WHERE LOWER(source_file) LIKE '%cases_and_events%' "
                "  AND LOWER(COALESCE(import_type, '')) != 'tombstone' "
                "ORDER BY COALESCE(finished_at, started_at, created_at) DESC, created_at DESC "
                "LIMIT 1"
            )
        )
    ).mappings().first()

    if cases_row is not None:
        inserted = int(cases_row.get("inserted_rows") or 0)
        accepted = int(cases_row.get("accepted_rows") or 0)
        result["new_in_latest_batch"] = inserted if inserted > 0 else accepted

    return result


async def _fetch_monthly_usage_meter(
    session: AsyncSession, month_key: str
) -> Optional[dict[str, Any]]:
    """Read `ai_usage_meters` table (CRM-106 / CRM-116) safely across PostgreSQL & SQLite."""
    if not await _table_exists(session, "ai_usage_meters"):
        return None
    from sqlalchemy import or_
    from models import AIUsageMeter

    row = (
        await session.execute(
            select(AIUsageMeter)
            .where(
                or_(
                    AIUsageMeter.month_key == month_key,
                    AIUsageMeter.year_month == month_key,
                )
            )
            .limit(1)
        )
    ).scalars().first()
    if row is None:
        return None
    return {
        "packages_count": max(int(row.packages_count or 0), int(row.package_count or 0)),
        "calls_count": max(
            int(row.calls_count or 0),
            int(row.call_count or 0),
            int(row.total_calls or 0),
        ),
        "total_cost_vnd": max(
            float(row.total_cost_vnd or 0.0),
            float(getattr(row, "estimated_cost_vnd", 0.0) or 0.0),
        ),
        "monthly_package_cap": int(row.monthly_package_cap) if row.monthly_package_cap else None,
        "monthly_call_cap": int(row.monthly_call_cap) if row.monthly_call_cap else None,
        "monthly_cost_cap_vnd": (
            float(row.monthly_cost_cap_vnd) if row.monthly_cost_cap_vnd is not None else None
        ),
    }


async def get_dashboard_summary(
    session: AsyncSession,
    *,
    include_governance_details: bool = True,
    current_user: Optional[dict[str, Any]] = None,
    now: Optional[datetime] = None,
) -> dict[str, Any]:
    """Aggregate real DB metrics for the SongNhat RFP Dashboard (CRM-115 / CRM-147).

    Returns 4 structured sections:
      - `kpis`: queue counters & assistance/escalation rates
      - `priority_queue`: up to 20 prioritized tickets (1. Hazard/Escalated, 2. Expiring <= 24h, 3. Pending Review, 4. HOLD)
      - `outcome_lifecycle`: strictly separated 9-state REV 05 counters
      - `operations_health`: batch freshness (DAT 08), passage cap, revocations, P95 latency,
        and (for MANAGER/ADMIN only) monthly budget/cost caps and AI kill-switch status.
    """
    from app.api.deps import normalize_to_legacy_role
    from app.repositories import copilot_repository, revocation_repository
    from models import CopilotPackage, KnowledgePassage, Product, RevokedEntity, Ticket

    if not revocation_repository.is_authoritative_check_available():
        raise revocation_repository.RevocationStoreUnavailableError(
            "Authoritative authorization service unavailable; failing closed"
        )
    authoritative_revocations = revocation_repository.list_revocations()

    distinct_revocations: set[tuple[str, str]] = set()
    revoked_source_ids: set[str] = set()
    revoked_case_ids: set[str] = set()

    for bucket_name, tt_name in (("users", "user"), ("sources", "source"), ("cases", "case")):
        for item in authoritative_revocations.get(bucket_name, []):
            tid_val = str(item.get("target_id") or "").strip()
            if not tid_val:
                continue
            key_norm = tid_val.lower() if tt_name == "user" else tid_val
            distinct_revocations.add((tt_name, key_norm))
            if tt_name == "source":
                revoked_source_ids.add(tid_val)
            elif tt_name == "case":
                revoked_case_ids.add(tid_val)
                revoked_case_ids.add(tid_val.lower())

    if await _table_exists(session, "revoked_entities"):
        rev_rows = list((await session.execute(select(RevokedEntity))).scalars().all())
        for rev_obj in rev_rows:
            tt_val = str(getattr(rev_obj, "target_type", "") or "").strip().lower()
            tid_val = str(getattr(rev_obj, "target_id", "") or "").strip()
            if not tt_val or not tid_val:
                continue
            key_norm = tid_val.lower() if tt_val == "user" else tid_val
            distinct_revocations.add((tt_val, key_norm))
            if tt_val == "source":
                revoked_source_ids.add(tid_val)
            elif tt_val == "case":
                revoked_case_ids.add(tid_val)
                revoked_case_ids.add(tid_val.lower())

    active_revocations = len(distinct_revocations)

    effective_now = ensure_utc(now) or datetime.now(timezone.utc)
    expiring_cutoff = effective_now + timedelta(hours=24)
    month_start = effective_now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    month_key = f"{effective_now.year:04d}-{effective_now.month:02d}"

    # 1. Load Tickets + Product codes (excluding revoked cases and enforcing caller case/account scope)
    ticket_stmt = select(Ticket, Product.code).outerjoin(Product, Ticket.product_id == Product.id)
    raw_ticket_rows = list((await session.execute(ticket_stmt)).all())

    caller_legacy_role = normalize_to_legacy_role(current_user.get("role")) if current_user else ""
    allowed_cases = (
        set(str(c) for c in current_user["allowed_cases"])
        if current_user and caller_legacy_role != "administrator" and current_user.get("allowed_cases") is not None
        else None
    )
    allowed_accounts = (
        set(str(a) for a in current_user["allowed_accounts"])
        if current_user and caller_legacy_role != "administrator" and current_user.get("allowed_accounts") is not None
        else None
    )

    ticket_rows: list[tuple[Any, Any]] = []
    excluded_ticket_ids: set[Any] = set()
    for ticket, product_code in raw_ticket_rows:
        tid_str = str(ticket.id)
        tnum_str = str(getattr(ticket, "ticket_number", "") or "")
        if (
            tid_str in revoked_case_ids
            or tid_str.lower() in revoked_case_ids
            or (tnum_str and (tnum_str in revoked_case_ids or tnum_str.lower() in revoked_case_ids))
        ):
            excluded_ticket_ids.add(ticket.id)
            continue
        if allowed_cases is not None and tid_str not in allowed_cases and tnum_str not in allowed_cases:
            excluded_ticket_ids.add(ticket.id)
            continue
        t_acc = getattr(ticket, "account_id", None) or getattr(ticket, "account_key", None)
        if allowed_accounts is not None and t_acc is not None and str(t_acc) not in allowed_accounts:
            excluded_ticket_ids.add(ticket.id)
            continue
        ticket_rows.append((ticket, product_code))

    # 2. Load CopilotPackages ordered newest-first so we easily pick latest per ticket
    pkg_stmt = select(CopilotPackage).order_by(
        CopilotPackage.updated_at.desc(),
        CopilotPackage.created_at.desc(),
    )
    all_packages = list((await session.execute(pkg_stmt)).scalars().all())
    latest_pkg_by_ticket: dict[Any, Any] = {}
    for pkg in all_packages:
        if pkg.ticket_id in excluded_ticket_ids:
            continue
        if pkg.ticket_id not in latest_pkg_by_ticket:
            latest_pkg_by_ticket[pkg.ticket_id] = pkg

    # 3. Load KnowledgePassages for active approved count (excluding revoked sources)
    passages = list((await session.execute(select(KnowledgePassage))).scalars().all())
    active_approved_passages = 0
    for kp in passages:
        if not kp.is_approved:
            continue
        meta = kp.passage_metadata if isinstance(kp.passage_metadata, dict) else {}
        pkey = str(meta.get("passage_key") or "").strip()
        if (
            str(kp.id) in revoked_source_ids
            or (kp.document_code and kp.document_code in revoked_source_ids)
            or (pkey and pkey in revoked_source_ids)
        ):
            continue
        st = str(meta.get("status") or meta.get("effective_status") or "current").strip().lower()
        if st not in _INACTIVE_PASSAGE_STATUSES:
            active_approved_passages += 1

    # 5. Latest ingestion batch metrics (`run_ingestion_batches`, DAT 02 / DAT 08)
    batch_metrics = await _fetch_latest_batch_metrics(session)

    # 6. Compute KPIs, 9-state outcome_lifecycle (REV 05), and prioritized queue
    outcome_lifecycle: dict[str, int] = {
        OutcomeStatusEnum.DRAFT.value: 0,
        OutcomeStatusEnum.APPROVED.value: 0,
        OutcomeStatusEnum.EXPORTED.value: 0,
        OutcomeStatusEnum.ACTION_REPORTED.value: 0,
        OutcomeStatusEnum.ACTION_VERIFIED.value: 0,
        OutcomeStatusEnum.AWAITING_CUSTOMER.value: 0,
        OutcomeStatusEnum.CUSTOMER_CONFIRMED_RESOLVED.value: 0,
        OutcomeStatusEnum.ADMINISTRATIVELY_CLOSED.value: 0,
        OutcomeStatusEnum.REOPENED.value: 0,
    }

    open_tickets = 0
    hazard_escalated_count = 0
    pending_review_count = 0
    expiring_within_24h_count = 0
    hold_count = 0
    useful_packages = 0
    escalated_packages = 0

    priority_candidates: list[tuple[int, int, datetime, dict[str, Any]]] = []

    for ticket, product_code in ticket_rows:
        t_status = str(getattr(ticket, "status", "") or "").strip().upper()
        is_closed_ticket = t_status in {"RESOLVED", "CLOSED"}
        if not is_closed_ticket:
            open_tickets += 1

        is_hazard = bool(getattr(ticket, "is_hazard_escalated", False)) or t_status in {
            "ESCALATED",
            "HAZARD_ESCALATED",
        }
        if is_hazard:
            hazard_escalated_count += 1

        pkg = latest_pkg_by_ticket.get(ticket.id)
        pkg_status = str(getattr(pkg, "package_status", "COMPLETED") or "COMPLETED").strip().upper() if pkg else ""
        approval_status = str(getattr(pkg, "approval_status", "PENDING") or "PENDING").strip().upper() if pkg else ""
        inv_reason = getattr(pkg, "invalidation_reason", None) if pkg else None

        exp_dt: Optional[datetime] = None
        is_expiring_24h = False
        if pkg is not None and approval_status == "APPROVED" and not inv_reason:
            expired, exp_dt = is_approval_expired(
                getattr(pkg, "approval_expires_at", None),
                getattr(pkg, "reviewed_at", None),
                now=effective_now,
            )
            if not expired and exp_dt is not None and effective_now <= exp_dt <= expiring_cutoff:
                is_expiring_24h = True
                expiring_within_24h_count += 1

        is_hold = pkg is not None and pkg_status == "HOLD"
        is_pending_review = pkg is not None and approval_status == "PENDING" and not is_hold
        if is_hold:
            hold_count += 1
        if is_pending_review:
            pending_review_count += 1

        # Determine highest-urgency queue tier (1..4) for priority_queue
        tier: Optional[int] = None
        control_status: Optional[str] = None
        if is_hazard and not is_closed_ticket:
            tier = 1
            control_status = "HAZARD_ESCALATED"
        elif is_expiring_24h:
            tier = 2
            control_status = "EXPIRING_SOON"
        elif is_pending_review:
            tier = 3
            control_status = "PENDING_REVIEW"
        elif is_hold:
            tier = 4
            control_status = "HOLD"

        if tier is not None and control_status is not None:
            t_priority = str(getattr(ticket, "priority", "MEDIUM") or "MEDIUM").strip().upper()
            p_weight = _PRIORITY_WEIGHT.get(t_priority, 2)
            sort_ts = (
                exp_dt
                if (tier == 2 and exp_dt is not None)
                else (ensure_utc(getattr(ticket, "created_at", None)) or effective_now)
            )
            customer_name = (
                getattr(ticket, "intended_recipient", None)
                or getattr(ticket, "created_by", None)
            )
            priority_candidates.append(
                (
                    tier,
                    p_weight,
                    sort_ts,
                    {
                        "ticket_id": str(ticket.id),
                        "ticket_number": ticket.ticket_number,
                        "subject": ticket.subject,
                        "customer_name": customer_name,
                        "product_code": product_code,
                        "control_status": control_status,
                        "approval_expires_at": exp_dt.isoformat() if exp_dt else None,
                        "priority": t_priority,
                    },
                )
            )

    latest_packages = list(latest_pkg_by_ticket.values())
    total_packages = len(latest_packages)
    escalated_ticket_ids = {
        t.id
        for t, _ in ticket_rows
        if bool(getattr(t, "is_hazard_escalated", False))
        or str(getattr(t, "status", "") or "").strip().upper() in {"ESCALATED", "HAZARD_ESCALATED"}
    }

    for pkg in latest_packages:
        p_status = str(getattr(pkg, "package_status", "COMPLETED") or "COMPLETED").strip().upper()
        a_status = str(getattr(pkg, "approval_status", "PENDING") or "PENDING").strip().upper()
        intent_val = str(getattr(pkg, "intent", "") or "").strip().upper()

        if p_status != "HOLD" and a_status != "REJECTED":
            useful_packages += 1
        if (
            intent_val == "TECHNICAL_ESCALATION"
            or p_status in {"ESCALATED", "HAZARD_ESCALATED"}
            or pkg.ticket_id in escalated_ticket_ids
        ):
            escalated_packages += 1

        norm_outcome = normalize_outcome_status(getattr(pkg, "outcome_status", None))
        outcome_lifecycle[norm_outcome] = outcome_lifecycle.get(norm_outcome, 0) + 1

    total_tickets = len(ticket_rows)
    useful_assistance_rate = (
        round((useful_packages / total_packages) * 100.0, 2) if total_packages > 0 else 0.0
    )
    if total_packages > 0:
        escalation_rate = round((escalated_packages / total_packages) * 100.0, 2)
    elif total_tickets > 0:
        escalation_rate = round((hazard_escalated_count / total_tickets) * 100.0, 2)
    else:
        escalation_rate = 0.0

    priority_candidates.sort(key=lambda item: (item[0], item[1], item[2]))
    priority_queue = [item[3] for item in priority_candidates[:20]]

    # 7. Latency P95 & Monthly Usage / Cost Metering (OPS 02 / OPS 06 / SEC 08)
    latency_samples = [
        float(p.latency_ms)
        for p in all_packages
        if getattr(p, "latency_ms", None) is not None
    ]
    p95_latency_ms = compute_p95_latency_ms(latency_samples)

    latest_batch_dt = batch_metrics["latest_batch_at"]
    operations_health: dict[str, Any] = {
        "latest_batch_at": latest_batch_dt.isoformat() if latest_batch_dt else None,
        "batch_freshness_ok": is_batch_fresh(latest_batch_dt, now=effective_now, max_business_days=2),
        "last_batch_accepted": batch_metrics["last_batch_accepted"],
        "last_batch_quarantined": batch_metrics["last_batch_quarantined"],
        "active_approved_passages": active_approved_passages,
        "passage_cap": _env_int("KNOWLEDGE_PASSAGE_CAP", DEFAULT_PASSAGE_CAP),
        "active_revocations": active_revocations,
        "monthly_packages_used": None,
        "monthly_package_cap": None,
        "monthly_calls_used": None,
        "monthly_call_cap": None,
        "monthly_cost_vnd": None,
        "monthly_cost_cap_vnd": None,
        "p95_latency_ms": p95_latency_ms,
        "ai_generation_enabled": None,
    }

    if include_governance_details:
        month_packages = [
            p
            for p in all_packages
            if (ensure_utc(getattr(p, "created_at", None)) or month_start) >= month_start
        ]
        db_month_packages = len(month_packages)
        db_month_calls = 0
        db_month_cost_vnd = 0.0
        for p in month_packages:
            tu = p.token_usage if isinstance(getattr(p, "token_usage", None), dict) else {}
            calls = tu.get("calls") or tu.get("call_count") or tu.get("llm_calls")
            if isinstance(calls, (int, float)) and calls > 0:
                db_month_calls += int(calls)
            elif tu:
                db_month_calls += 1
            cost = getattr(p, "estimated_cost_vnd", None)
            if cost is None:
                cost = tu.get("cost_vnd") or tu.get("estimated_cost_vnd")
            if cost is not None:
                try:
                    cost_val = float(cost)
                    if cost_val >= 0:
                        db_month_cost_vnd += cost_val
                except (TypeError, ValueError):
                    pass

        meter_row = await _fetch_monthly_usage_meter(session, month_key)
        try:
            telemetry_calls = int(copilot_repository.get_monthly_call_count(session) or 0)
        except Exception:
            telemetry_calls = 0

        if meter_row is not None:
            monthly_packages_used = max(meter_row["packages_count"], db_month_packages)
            monthly_calls_used = max(meter_row["calls_count"], db_month_calls, telemetry_calls)
            monthly_cost_vnd = round(max(meter_row["total_cost_vnd"], db_month_cost_vnd), 2)
        else:
            monthly_packages_used = db_month_packages
            monthly_calls_used = max(db_month_calls, telemetry_calls)
            monthly_cost_vnd = round(db_month_cost_vnd, 2)

        pkg_cap = (
            meter_row["monthly_package_cap"]
            if (meter_row and meter_row.get("monthly_package_cap"))
            else _env_int("COPILOT_MAX_MONTHLY_PACKAGES", DEFAULT_MONTHLY_PACKAGE_CAP)
        )
        call_cap = (
            meter_row["monthly_call_cap"]
            if (meter_row and meter_row.get("monthly_call_cap"))
            else _env_int("COPILOT_MAX_MONTHLY_CALLS", DEFAULT_MONTHLY_CALL_CAP)
        )
        cost_cap = (
            meter_row["monthly_cost_cap_vnd"]
            if (meter_row and meter_row.get("monthly_cost_cap_vnd") is not None)
            else _env_float("COPILOT_MAX_MONTHLY_COST_VND", DEFAULT_MONTHLY_COST_CAP_VND)
        )

        ai_enabled = await _resolve_ai_generation_enabled(session)
        operations_health.update(
            {
                "monthly_packages_used": monthly_packages_used,
                "monthly_package_cap": pkg_cap,
                "monthly_calls_used": monthly_calls_used,
                "monthly_call_cap": call_cap,
                "monthly_cost_vnd": monthly_cost_vnd,
                "monthly_cost_cap_vnd": cost_cap,
                "ai_generation_enabled": ai_enabled,
            }
        )

    return {
        "kpis": {
            "open_tickets": open_tickets,
            "new_in_latest_batch": batch_metrics["new_in_latest_batch"],
            "pending_review_count": pending_review_count,
            "expiring_within_24h_count": expiring_within_24h_count,
            "hazard_escalated_count": hazard_escalated_count,
            "hold_count": hold_count,
            "useful_assistance_rate": useful_assistance_rate,
            "useful_packages": useful_packages,
            "total_packages": total_packages,
            "escalation_rate": escalation_rate,
        },
        "priority_queue": priority_queue,
        "outcome_lifecycle": outcome_lifecycle,
        "operations_health": operations_health,
    }
