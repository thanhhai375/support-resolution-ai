"""FastAPI router for Camunda 7 BPMN Ticket Triage, Approval APIs, PDF Export & KPI Stats (CRM-44, CRM-58, CRM-59, CRM-69, CRM-77).

Exposes:
  - `POST  /api/copilot/analyze`
  - `GET   /api/copilot/kpi` (alias: `/api/copilot/stats`, `/api/v1/copilot/kpi`)
  - `GET   /api/copilot/process/{ticket_id}/status`
  - `GET   /api/v1/copilot/{ticket_id}/approval`
  - `PATCH /api/v1/copilot/{ticket_id}/approve`
  - `PATCH /api/v1/copilot/{ticket_id}/reject`
  - `GET   /api/v1/copilot/{ticket_id}/export`
"""
import asyncio
import io
import logging
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Optional
from xml.sax.saxutils import escape

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import StreamingResponse
from pydantic import AliasChoices, BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/copilot", tags=["Camunda BPMN & Copilot Workflow"])
approval_router = APIRouter(prefix="/api/v1/copilot", tags=["Copilot Approval"])

from app.api.deps import get_current_user, require_role, require_role as _require_role  # noqa: E402
from app.main import _copilot_role_guard, get_db  # noqa: E402  (imported after routers exist to prevent circular ImportError)
from app.repositories import (  # noqa: E402
    copilot_repository,
    revocation_repository,
    ticket_repository,
    user_repository,
)
from app.schemas.copilot import OutcomeStatusEnum, OutcomeUpdateRequest  # noqa: E402
from app.services import auth_service  # noqa: E402

from app.camunda.worker import (  # noqa: E402
    ProcessAlreadyReviewedError,
    complete_human_approval,
    get_process_status,
    start_ticket_triage_process,
)
from app.services.copilot_engine import (  # noqa: E402
    DEFAULT_MODEL_VERSION,
    DEFAULT_PROMPT_VERSION,
    build_manual_fallback,
    get_max_monthly_calls,
    get_max_monthly_cost_vnd,
    get_max_monthly_packages,
    get_unit_cost_per_package_vnd,
    is_ai_generation_enabled,
    get_ai_generation_disabled_reason,
    run_copilot_pipeline,
    strip_internal_citation_tags,
)
from app.services.procedural_whitelist import (  # noqa: E402
    PROCEDURAL_WHITELIST,
    build_procedural_metadata,
    enforce_whitelist_approval_integrity,
)

# In-memory fallback cache for approval packages when running without DB (e.g. standalone unit tests)
_APPROVAL_CACHE: dict[str, dict[str, Any]] = {}


def reset_approval_cache() -> None:
    """Clear in-memory approval cache (used in unit tests)."""
    _APPROVAL_CACHE.clear()


def evict_revoked_from_approval_cache(target_type: str, target_id: str) -> int:
    """Immediately purge entries matching a revoked `user`, `case`, or `source` from `_APPROVAL_CACHE` (DEMO-06 / SEC 04)."""
    tt = str(target_type or "").strip().lower()
    tid = str(target_id or "").strip()
    if not tt or not tid or not _APPROVAL_CACHE:
        return 0

    tid_lower = tid.lower()
    keys_to_remove: list[str] = []

    for cache_key, entry in list(_APPROVAL_CACHE.items()):
        if not isinstance(entry, dict):
            continue
        if tt == "case":
            candidates = (
                str(cache_key).strip().lower(),
                str(entry.get("ticket_id") or "").strip().lower(),
                str(entry.get("ticket_number") or "").strip().lower(),
            )
            if tid_lower in candidates:
                keys_to_remove.append(cache_key)
        elif tt == "user":
            user_fields = (
                str(entry.get("approved_by") or "").strip().lower(),
                str(entry.get("rejected_by") or "").strip().lower(),
                str(entry.get("intended_recipient") or "").strip().lower(),
                str(entry.get("created_by") or "").strip().lower(),
            )
            if tid_lower in user_fields:
                keys_to_remove.append(cache_key)
        elif tt == "source":
            matched_source = False
            sv = entry.get("source_versions")
            if isinstance(sv, dict) and any(str(k).strip() == tid for k in sv.keys()):
                matched_source = True
            if not matched_source:
                for cit in list(entry.get("citations") or []):
                    if not isinstance(cit, dict):
                        continue
                    for ckey in ("passage_id", "source_id", "id", "document_code"):
                        if str(cit.get(ckey) or "").strip() == tid:
                            matched_source = True
                            break
                    if matched_source:
                        break
            if matched_source:
                keys_to_remove.append(cache_key)

    for k in keys_to_remove:
        _APPROVAL_CACHE.pop(k, None)
    return len(keys_to_remove)


def _build_superseded_warning(superseded_sources: list[dict[str, Any]]) -> Optional[str]:
    if not superseded_sources:
        return None
    parts: list[str] = []
    for item in superseded_sources:
        doc_label = (
            item.get("document_code")
            or item.get("document_title")
            or item.get("passage_id")
            or "Tài liệu"
        )
        rev_label = item.get("revision") or item.get("version") or ""
        ref_label = item.get("supersession_ref")
        text = f"{doc_label} ({rev_label})" if rev_label else str(doc_label)
        if ref_label:
            text += f" -> bản thay thế: {ref_label}"
        parts.append(text)
    return (
        "Cảnh báo tài liệu hết hiệu lực (superseded): "
        + "; ".join(parts)
        + ". Vui lòng kiểm tra bản hiện hành trước khi phê duyệt."
    )


def _normalize_manual_fallback(raw_fallback: Any, fallback_hint: str) -> dict[str, Any]:
    """Guarantee HOLD manual_fallback always includes non-empty search_keywords and response_template."""
    default_fb = build_manual_fallback(fallback_hint)
    if not isinstance(raw_fallback, dict):
        return default_fb
    merged = dict(raw_fallback)
    keywords = [
        str(k).strip()
        for k in (merged.get("search_keywords") or [])
        if isinstance(k, str) and str(k).strip()
    ]
    merged["search_keywords"] = keywords or default_fb["search_keywords"]
    template = str(merged.get("response_template") or "").strip()
    merged["response_template"] = template or default_fb["response_template"]
    return merged


def _coerce_non_negative_float(value: Any, default: float = 0.0) -> float:
    if value is None:
        return default
    try:
        parsed = float(value)
        return round(max(0.0, parsed), 2)
    except (TypeError, ValueError):
        return default


def _normalize_package_response_payload(
    record: dict[str, Any],
    *,
    ticket_hint: str = "",
    live_passages_by_id: Optional[dict[str, Any]] = None,
    extra_superseded_sources: Optional[list[dict[str, Any]]] = None,
) -> dict[str, Any]:
    """Sanitize `[passage_id:...]` from customer drafts and guarantee complete technical fields (CRM-136)."""
    out = dict(record)
    raw_draft = (
        out.get("draft_response")
        or out.get("customer_draft")
        or out.get("draft")
        or ""
    )
    clean_draft = strip_internal_citation_tags(raw_draft)
    out["draft"] = clean_draft
    out["customer_draft"] = clean_draft
    out["draft_response"] = clean_draft
    if "draft_reply" in out:
        if out.get("is_hazard_escalated") and out.get("draft_reply") == "":
            out["draft_reply"] = ""
        else:
            out["draft_reply"] = strip_internal_citation_tags(out.get("draft_reply") or clean_draft)

    live_map = live_passages_by_id or {}
    normalized_citations: list[dict[str, Any]] = []
    for raw_cit in list(out.get("citations") or []):
        if not isinstance(raw_cit, dict):
            continue
        pid = str(raw_cit.get("passage_id") or raw_cit.get("id") or "").strip()
        kp = live_map.get(pid) if pid else None
        normalized_citations.append(ticket_repository.normalize_citation_dict(raw_cit, kp=kp))
    out["citations"] = normalized_citations

    # Latencies: always valid floats >= 0.0 (never None)
    raw_ret = out.get("retrieval_latency_ms")
    raw_gen = out.get("generation_latency_ms")
    raw_tot = out.get("latency_ms")
    if raw_ret is None and raw_gen is None and raw_tot is not None:
        tot_ms = _coerce_non_negative_float(raw_tot, 0.0)
        ret_ms = 0.0
        gen_ms = tot_ms
    else:
        ret_ms = _coerce_non_negative_float(raw_ret, 0.0)
        gen_ms = _coerce_non_negative_float(raw_gen, 0.0)
        tot_ms = (
            _coerce_non_negative_float(raw_tot, 0.0)
            if raw_tot is not None
            else round(ret_ms + gen_ms, 2)
        )
    out["retrieval_latency_ms"] = ret_ms
    out["generation_latency_ms"] = gen_ms
    out["latency_ms"] = tot_ms

    tel = dict(out.get("telemetry") or {})
    tel["retrieval_latency_ms"] = ret_ms
    tel["generation_latency_ms"] = gen_ms
    tel["latency_ms"] = tot_ms
    tel.setdefault("model_version", out.get("model_version") or DEFAULT_MODEL_VERSION)
    tel.setdefault("prompt_version", out.get("prompt_version") or DEFAULT_PROMPT_VERSION)
    tel.setdefault("token_usage", dict(out.get("token_usage") or {}))
    tel.setdefault(
        "grounding_score",
        float(out["grounding_score"]) if out.get("grounding_score") is not None else 1.0,
    )
    out["telemetry"] = tel

    # source_versions: keep locked map if non-empty, otherwise derive from normalized citations
    raw_sv = out.get("source_versions")
    if isinstance(raw_sv, dict) and raw_sv:
        out["source_versions"] = {str(k): str(v) for k, v in raw_sv.items() if str(k).strip() and str(v).strip()}
    else:
        out["source_versions"] = ticket_repository.extract_source_versions(normalized_citations)

    # HOLD metadata completeness
    pkg_status = str(out.get("status") or "COMPLETED").strip().upper()
    out["status"] = pkg_status
    if pkg_status == "HOLD":
        if not str(out.get("hold_reason") or "").strip():
            out["hold_reason"] = (
                "Gói hỗ trợ đang tạm giữ xử lý tự động (HOLD) để kỹ sư đối chiếu tài liệu gốc."
            )
        if not str(out.get("hold_reason_code") or "").strip():
            out["hold_reason_code"] = _infer_hold_reason_code(out.get("hold_reason"))
        if not str(out.get("next_step") or "").strip():
            out["next_step"] = (
                "Tra cứu Kho tri thức thủ công theo từ khóa gợi ý và phản hồi khách hàng sau khi xác minh tài liệu gốc."
            )
        fallback_hint = ticket_hint or str(out.get("case_summary") or out.get("hold_reason") or clean_draft)
        out["manual_fallback"] = _normalize_manual_fallback(out.get("manual_fallback"), fallback_hint)

    # Superseded source warnings (from live DB check, persisted procedural_metadata, and/or citations)
    proc_meta_dict = out.get("procedural_metadata") if isinstance(out.get("procedural_metadata"), dict) else {}
    persisted_superseded = list(proc_meta_dict.get("superseded_warnings") or [])
    superseded_list: list[dict[str, Any]] = []
    seen_sup: set[str] = set()
    for src in (
        list(extra_superseded_sources or [])
        + list(out.get("superseded_warnings") or [])
        + list(out.get("superseded_sources") or [])
        + persisted_superseded
    ):
        if not isinstance(src, dict):
            continue
        skey = str(
            src.get("passage_id")
            or src.get("document_code")
            or src.get("document_title")
            or src.get("warning_message")
            or ""
        )
        if skey and skey in seen_sup:
            continue
        if skey:
            seen_sup.add(skey)
        superseded_list.append(dict(src))
    for cit in normalized_citations:
        if str(cit.get("status") or "").strip().lower() == "superseded":
            skey = str(cit.get("passage_id") or cit.get("document_code") or cit.get("document_title") or "")
            if skey and skey in seen_sup:
                continue
            if skey:
                seen_sup.add(skey)
            superseded_list.append(
                {
                    "passage_id": cit.get("passage_id"),
                    "document_code": cit.get("document_code"),
                    "document_title": cit.get("document_title") or cit.get("document_name"),
                    "version": cit.get("version"),
                    "revision": cit.get("revision"),
                    "status": "superseded",
                    "supersession_ref": cit.get("supersession_ref"),
                }
            )
    out["superseded_sources"] = superseded_list
    out["has_superseded_sources"] = bool(superseded_list)
    out["superseded_warning"] = _build_superseded_warning(superseded_list)
    proc_meta_obj = out.get("procedural_metadata") or out.get("whitelist_verification")
    if isinstance(proc_meta_obj, dict) and isinstance(proc_meta_obj.get("emergency_escalation"), dict):
        out["emergency_escalation"] = dict(proc_meta_obj["emergency_escalation"])
    elif isinstance(out.get("emergency_escalation"), dict):
        out["emergency_escalation"] = dict(out["emergency_escalation"])
    out["superseded_warnings"] = [dict(item) for item in superseded_list]
    out["has_superseded_source"] = bool(superseded_list)
    out.setdefault("approval_expires_at", None)
    return out


def cache_copilot_package(ticket_id: str, package_dict: dict[str, Any]) -> None:
    """Record a newly generated Copilot Support Package as PENDING in the fallback cache."""
    key = str(ticket_id)
    normalized = _normalize_package_response_payload(package_dict)
    draft_text = normalized["draft"]
    proc_meta = normalized.get("procedural_metadata") or normalized.get("whitelist_verification")
    _APPROVAL_CACHE[key] = {
        "ticket_id": key,
        "intent": normalized.get("intent") or "TECHNICAL_ESCALATION",
        "draft": draft_text,
        "customer_draft": draft_text,
        "draft_response": draft_text,
        "internal_summary": normalized.get("internal_summary"),
        "citations": list(normalized.get("citations") or []),
        "missing_facts": list(normalized.get("missing_facts") or []),
        "next_step": normalized.get("next_step"),
        "status": normalized.get("status", "COMPLETED"),
        "hold_reason": normalized.get("hold_reason"),
        "hold_reason_code": normalized.get("hold_reason_code"),
        "manual_fallback": normalized.get("manual_fallback"),
        "model_version": normalized.get("model_version") or DEFAULT_MODEL_VERSION,
        "prompt_version": normalized.get("prompt_version") or DEFAULT_PROMPT_VERSION,
        "token_usage": dict(normalized.get("token_usage") or {}),
        "retrieval_latency_ms": normalized["retrieval_latency_ms"],
        "generation_latency_ms": normalized["generation_latency_ms"],
        "latency_ms": normalized["latency_ms"],
        "estimated_cost_vnd": float(normalized.get("estimated_cost_vnd") or 0.0),
        "telemetry": dict(normalized.get("telemetry") or {}),
        "grounding_score": normalized.get("grounding_score"),
        "quarantined_passages": list(normalized.get("quarantined_passages") or []),
        "conflicting_references": list(normalized.get("conflicting_references") or []),
        "procedural_metadata": dict(proc_meta) if isinstance(proc_meta, dict) else None,
        "whitelist_verification": dict(proc_meta) if isinstance(proc_meta, dict) else None,
        "commercial_routing": normalized.get("commercial_routing"),
        "is_hazard_escalated": bool(normalized.get("is_hazard_escalated", False)),
        "approval_status": "PENDING",
        "rejection_reason": None,
        "approved_by": None,
        "approved_at": None,
        "rejected_by": None,
        "rejected_at": None,
        "intended_recipient": None,
        "approved_text_hash": None,
        "source_versions": dict(normalized.get("source_versions") or {}),
        "policy_version": None,
        "approval_expires_at": normalized.get("approval_expires_at"),
        "invalidation_reason": None,
        "has_superseded_sources": normalized["has_superseded_sources"],
        "superseded_sources": list(normalized["superseded_sources"]),
        "superseded_warning": normalized["superseded_warning"],
        "has_superseded_source": normalized["has_superseded_source"],
        "superseded_warnings": list(normalized["superseded_warnings"]),
        "outcome_status": OutcomeStatusEnum.DRAFT.value,
        "outcome_evidence": {},
    }


class CamundaAnalyzeRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    ticket_description: str = Field(..., min_length=1)
    ticket_id: Optional[str] = Field(default=None)
    product_id: Optional[uuid.UUID] = Field(default=None)
    limit: Optional[int] = Field(default=3, ge=1, le=10)
    internal_notes: Optional[Any] = Field(default=None)
    approved_commercial_decision: Optional[dict[str, Any]] = Field(
        default=None,
        validation_alias=AliasChoices("approved_commercial_decision", "authoritative_decision"),
    )


@router.post("/analyze")
async def analyze_with_camunda_workflow(
    payload: CamundaAnalyzeRequest,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(_copilot_role_guard),
) -> dict[str, Any]:
    """Run Copilot analysis and start a Camunda BPMN process instance when `CAMUNDA_URL` is set.

    This is the single `POST /api/copilot/analyze` handler: it uses the shared DB session
    (real retriever + saved `copilot_packages`) and enforces uniform user/case/source revocation (SEC 01 / SEC 04).
    """
    normalized_caller = _normalize_user_for_legacy_guard(current_user)
    candidate_case_ids: list[str] = []
    effective_account_id: Optional[str] = None
    if payload.ticket_id:
        candidate_case_ids.append(str(payload.ticket_id).strip())
        if isinstance(db, AsyncSession) and hasattr(db, "execute"):
            try:
                from models import Ticket

                resolved_tid = await _resolve_ticket_uuid_in_session(db, str(payload.ticket_id))
                t_row = (await db.execute(select(Ticket).where(Ticket.id == resolved_tid))).scalars().first()
                if t_row is not None:
                    for cid_val in (str(t_row.id), str(getattr(t_row, "ticket_number", "") or "")):
                        if cid_val and cid_val not in candidate_case_ids:
                            candidate_case_ids.append(cid_val)
                    effective_account_id = getattr(t_row, "account_id", None) or getattr(t_row, "account_key", None)
            except Exception:
                pass

    try:
        revoked_case_id = next(
            (cid for cid in candidate_case_ids if cid and revocation_repository.is_case_revoked(cid)),
            None,
        )
        allowed_cases = normalized_caller.get("allowed_cases")
        if revoked_case_id is not None:
            effective_case_id = revoked_case_id
        elif candidate_case_ids:
            if allowed_cases is not None:
                effective_case_id = next(
                    (cid for cid in candidate_case_ids if cid in allowed_cases),
                    candidate_case_ids[0],
                )
            else:
                effective_case_id = candidate_case_ids[0]
        else:
            effective_case_id = next(iter(allowed_cases), "copilot-analyze") if allowed_cases else "copilot-analyze"

        auth_service.verify_retrieval_access(
            normalized_caller,
            case_id=effective_case_id,
            account_id=effective_account_id,
        )
    except (
        auth_service.PolicyServiceUnavailableError,
        revocation_repository.RevocationStoreUnavailableError,
    ) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except (auth_service.AccessRevokedError, auth_service.InsufficientScopeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc

    # CRM-119 / SEC-08: chặn ngay tại API trước khi vào pipeline.
    # Engine vẫn tự kiểm tra lần nữa để bảo vệ mọi caller nội bộ khác.
    try:
        ai_enabled = await is_ai_generation_enabled(db)
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "AI_KILL_SWITCH_UNAVAILABLE",
                "status": "HOLD",
                "reason": "Cannot verify AI emergency control because the database is unavailable.",
                "message": "Không thể xác minh trạng thái Kill Switch. Hệ thống đã chặn yêu cầu AI để đảm bảo an toàn.",
                "manual_fallback": {
                    "path": "/api/knowledge",
                    "instruction": "Tra cứu tài liệu kỹ thuật đã được phê duyệt hoặc chuyển cấp kỹ sư trực."
                }
            },
        ) from exc

    if not ai_enabled:
        reason = (await get_ai_generation_disabled_reason(db) or "").strip()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "AI_EMERGENCY_DISABLED",
                "status": "HOLD",
                "reason": reason or "AI generation has been disabled by an administrator.",
                "message": "Không gửi yêu cầu tới AI provider. Vui lòng tra cứu Kho tri thức thủ công hoặc chuyển cấp kỹ sư trực.",
                "manual_fallback": {
                    "path": "/api/knowledge",
                    "instruction": "Tra cứu tài liệu kỹ thuật đã được phê duyệt theo model, mã lỗi và Serial thiết bị.",
                },
            },
        )

    try:
        package = await run_copilot_pipeline(
            ticket_description=payload.ticket_description,
            ticket_id=payload.ticket_id,
            db=db,
            product_id=payload.product_id,
            limit=payload.limit or 3,
            internal_notes=payload.internal_notes,
            approved_commercial_decision=payload.approved_commercial_decision,
        )
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "AI_KILL_SWITCH_UNAVAILABLE",
                "status": "HOLD",
                "reason": "Cannot verify AI emergency control.",
                "message": "Không thể xác minh trạng thái Kill Switch. Yêu cầu AI đã bị chặn.",
                "manual_fallback": {
                    "path": "/api/knowledge",
                    "instruction": "Tra cứu tài liệu kỹ thuật đã được phê duyệt hoặc chuyển cấp kỹ sư trực."
                }
            },
        ) from exc
    except (
        auth_service.PolicyServiceUnavailableError,
        revocation_repository.RevocationStoreUnavailableError,
    ) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    # run_copilot_pipeline returns a Pydantic package, not a dict.
    raw_result = (
        package.model_dump(mode="json")
        if hasattr(package, "model_dump")
        else dict(package)
    )

    # CRM-147 / SEC 04: Uniform source revocation check on POST /api/copilot/analyze (fail-closed 503 on store outage).
    try:
        for cit in list(raw_result.get("citations") or []):
            if not isinstance(cit, dict):
                continue
            for ckey in ("passage_id", "source_id", "id", "document_code"):
                sid = str(cit.get(ckey) or "").strip()
                if sid and revocation_repository.is_source_revoked(sid):
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail=f"Knowledge source '{sid}' has been withdrawn or revoked",
                    )

        if (
            not raw_result.get("is_hazard_escalated")
            and not raw_result.get("citations")
            and isinstance(db, AsyncSession)
            and hasattr(db, "execute")
        ):
            revoked_sources = revocation_repository.list_revocations().get("sources", [])
            if revoked_sources:
                from models import KnowledgePassage
                from app.services.retriever import extract_search_tokens

                revoked_ids = {str(r["target_id"]).strip() for r in revoked_sources if r.get("target_id")}
                kp_stmt = select(KnowledgePassage).where(KnowledgePassage.is_approved.is_(True))
                if payload.product_id is not None:
                    kp_stmt = kp_stmt.where(KnowledgePassage.product_id == payload.product_id)
                kp_rows = (await db.execute(kp_stmt)).scalars().all()
                desc_lower = payload.ticket_description.lower()
                toks = extract_search_tokens(payload.ticket_description)
                probes = [t.lower() for t in (toks["codes"] + toks["phrases"] + toks["keywords"][:5])]
                for kp in kp_rows:
                    matched_revoked = None
                    kp_meta = kp.passage_metadata if isinstance(kp.passage_metadata, dict) else {}
                    pkey = str(kp_meta.get("passage_key") or "").strip()
                    if str(kp.id) in revoked_ids:
                        matched_revoked = str(kp.id)
                    elif kp.document_code and kp.document_code in revoked_ids:
                        matched_revoked = kp.document_code
                    elif pkey and pkey in revoked_ids:
                        matched_revoked = pkey
                    if matched_revoked:
                        haystack = f"{kp.document_name or ''} {kp.section_name or ''} {kp.passage_content or ''}".lower()
                        if (
                            not probes
                            or any(p in haystack for p in probes)
                            or (kp.document_code and kp.document_code.lower() in desc_lower)
                        ):
                            raise HTTPException(
                                status_code=status.HTTP_403_FORBIDDEN,
                                detail=f"Knowledge source '{matched_revoked}' has been withdrawn or revoked",
                            )
    except revocation_repository.RevocationStoreUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    live_passages_by_id: dict[str, Any] = {}
    extra_superseded: list[dict[str, Any]] = []
    if isinstance(db, AsyncSession) and raw_result.get("citations"):
        try:
            src_check = await ticket_repository.inspect_live_source_integrity(
                db,
                raw_result.get("citations"),
                raw_result.get("source_versions"),
            )
            live_passages_by_id = dict(src_check.get("live_passages_by_id") or {})
            extra_superseded = list(src_check.get("superseded_sources") or [])
        except Exception:
            pass
    result = _normalize_package_response_payload(
        raw_result,
        ticket_hint=payload.ticket_description,
        live_passages_by_id=live_passages_by_id,
        extra_superseded_sources=extra_superseded,
    )
    if payload.ticket_id:
        cache_copilot_package(str(payload.ticket_id), result)

    effective_ticket_id = str(payload.ticket_id) if payload.ticket_id else "latest"
    proc = await start_ticket_triage_process(
        ticket_id=effective_ticket_id,
        ticket_description=payload.ticket_description,
        intent=result["intent"],
        is_hazard_escalated=bool(result.get("is_hazard_escalated", False)),
    )
    if proc is not None:
        result["process_instance_id"] = proc.get("process_instance_id")
        result["camunda_topic"] = proc.get("routed_topic")
    else:
        result["process_instance_id"] = None
        result["camunda_topic"] = None

    return result


@router.get("/process/{ticket_id}/status")
async def get_copilot_process_status(ticket_id: str) -> dict[str, Any]:
    """Return the Camunda BPMN process status for `ticket_id` (CRM-44)."""
    record = await get_process_status(ticket_id)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No Camunda BPMN process instance found for ticket '{ticket_id}'",
        )
    return record


async def compute_copilot_kpi_stats(db: Optional[AsyncSession] = None) -> dict[str, Any]:
    """Aggregate Copilot KPIs (Useful Assistance Rate & Engineer Escalation Rate) from DB (CRM-77)."""
    from models import Category, CopilotPackage, Ticket

    async def _query(session: AsyncSession) -> tuple[list[tuple[Any, Any]], list[Any]]:
        ticket_stmt = select(Ticket, Category.code).outerjoin(Category, Ticket.category_id == Category.id)
        ticket_rows = list((await session.execute(ticket_stmt)).all())
        pkg_stmt = select(CopilotPackage).order_by(
            CopilotPackage.updated_at.desc(),
            CopilotPackage.created_at.desc(),
        )
        pkg_rows = list((await session.execute(pkg_stmt)).scalars().all())
        return ticket_rows, pkg_rows

    if db is not None and hasattr(db, "execute"):
        ticket_rows, pkg_rows = await _query(db)
    else:
        import app.main as app_main

        await app_main.ensure_db_initialized()
        async with app_main.AsyncSessionLocal() as session:
            if not hasattr(session, "execute"):
                ticket_rows, pkg_rows = [], []
            else:
                ticket_rows, pkg_rows = await _query(session)

    latest_pkg_by_ticket: dict[Any, Any] = {}
    for pkg in pkg_rows:
        if pkg.ticket_id not in latest_pkg_by_ticket:
            latest_pkg_by_ticket[pkg.ticket_id] = pkg

    latest_packages = list(latest_pkg_by_ticket.values())
    total_packages = len(latest_packages)
    approved_packages = sum(
        1 for p in latest_packages if _normalize_approval_status(p.approval_status) == "APPROVED"
    )
    rejected_packages = sum(
        1 for p in latest_packages if _normalize_approval_status(p.approval_status) == "REJECTED"
    )
    pending_packages = sum(
        1 for p in latest_packages if _normalize_approval_status(p.approval_status) == "PENDING"
    )
    reviewed_packages = approved_packages + rejected_packages
    hold_packages = sum(
        1 for p in latest_packages if str(getattr(p, "package_status", "") or "").strip().upper() == "HOLD"
    )
    useful_packages = sum(
        1
        for p in latest_packages
        if str(getattr(p, "package_status", "COMPLETED") or "COMPLETED").strip().upper() != "HOLD"
        and _normalize_approval_status(p.approval_status) != "REJECTED"
    )

    useful_assistance_rate = (
        round((approved_packages / reviewed_packages) * 100.0, 1) if reviewed_packages > 0 else 0.0
    )

    grounding_vals = [
        float(p.grounding_score) for p in latest_packages if getattr(p, "grounding_score", None) is not None
    ]
    average_grounding_score = (
        round((sum(grounding_vals) / len(grounding_vals)) * 100.0, 1) if grounding_vals else 0.0
    )
    latency_vals = [float(p.latency_ms) for p in latest_packages if getattr(p, "latency_ms", None) is not None]
    average_latency_ms = round(sum(latency_vals) / len(latency_vals), 2) if latency_vals else 0.0

    total_tickets = len(ticket_rows)
    resolved_tickets = sum(
        1 for t, _ in ticket_rows if str(getattr(t, "status", "") or "").strip().upper() in {"RESOLVED", "CLOSED"}
    )
    hazard_escalated_tickets = sum(1 for t, _ in ticket_rows if bool(getattr(t, "is_hazard_escalated", False)))

    escalated_tickets = 0
    for ticket, category_code in ticket_rows:
        pkg = latest_pkg_by_ticket.get(ticket.id)
        is_hazard = bool(getattr(ticket, "is_hazard_escalated", False))
        if pkg is not None:
            pkg_intent = str(getattr(pkg, "intent", "") or "").strip().upper()
            pkg_status = str(getattr(pkg, "package_status", "") or "").strip().upper()
            pkg_approval = _normalize_approval_status(pkg.approval_status)
            if (
                is_hazard
                or pkg_intent == "TECHNICAL_ESCALATION"
                or pkg_status == "HOLD"
                or pkg_approval == "REJECTED"
            ):
                escalated_tickets += 1
        else:
            if is_hazard or str(category_code or "").strip().upper() == "TECHNICAL_ESCALATION":
                escalated_tickets += 1

    escalated_packages = sum(
        1
        for p in latest_packages
        if str(getattr(p, "intent", "") or "").strip().upper() == "TECHNICAL_ESCALATION"
        or str(getattr(p, "package_status", "") or "").strip().upper() == "HOLD"
        or _normalize_approval_status(p.approval_status) == "REJECTED"
    )

    if total_tickets > 0:
        escalation_denominator = total_tickets
        escalated_count = escalated_tickets
        safety_alert_rate = round((hazard_escalated_tickets / total_tickets) * 100.0, 1)
    elif total_packages > 0:
        escalation_denominator = total_packages
        escalated_count = escalated_packages
        safety_alert_rate = 0.0
    else:
        escalation_denominator = 0
        escalated_count = 0
        safety_alert_rate = 0.0

    engineer_escalation_rate = (
        round((escalated_count / escalation_denominator) * 100.0, 1) if escalation_denominator > 0 else 0.0
    )

    has_review_data = reviewed_packages > 0
    has_escalation_data = escalation_denominator > 0

    return {
        "useful_assistance_rate": useful_assistance_rate,
        "usefulAssistanceRate": useful_assistance_rate,
        "useful_assistance_target": 80.0,
        "engineer_escalation_rate": engineer_escalation_rate,
        "engineerEscalationRate": engineer_escalation_rate,
        "escalation_rate": engineer_escalation_rate,
        "safety_alert_rate": safety_alert_rate,
        "safetyAlertRate": safety_alert_rate,
        "total_tickets": total_tickets,
        "totalTickets": total_tickets,
        "resolved_tickets": resolved_tickets,
        "resolvedTickets": resolved_tickets,
        "hazard_escalated_tickets": hazard_escalated_tickets,
        "escalated_tickets": escalated_count,
        "escalatedTickets": escalated_count,
        "escalation_denominator": escalation_denominator,
        "total_packages": total_packages,
        "totalPackages": total_packages,
        "useful_packages": useful_packages,
        "escalated_packages": escalated_packages,
        "reviewed_packages": reviewed_packages,
        "reviewedPackages": reviewed_packages,
        "approved_packages": approved_packages,
        "approvedPackages": approved_packages,
        "rejected_packages": rejected_packages,
        "rejectedPackages": rejected_packages,
        "pending_packages": pending_packages,
        "pendingPackages": pending_packages,
        "hold_packages": hold_packages,
        "average_grounding_score": average_grounding_score,
        "average_latency_ms": average_latency_ms,
        "has_review_data": has_review_data,
        "hasReviewData": has_review_data,
        "has_escalation_data": has_escalation_data,
        "hasEscalationData": has_escalation_data,
        "monthly_budget": build_monthly_budget_report(db),
    }


def build_monthly_budget_report(db: Optional[AsyncSession] = None) -> dict[str, Any]:
    """Return persistent monthly OPS 06 call/package/token/cost VND budget telemetry from DB (CRM-106 / CRM-118)."""
    summary = copilot_repository.get_telemetry_summary(db)
    max_calls = get_max_monthly_calls()
    max_packages = get_max_monthly_packages()
    max_cost_vnd = get_max_monthly_cost_vnd()
    unit_cost_vnd = get_unit_cost_per_package_vnd()
    total_calls = int(summary.get("total_calls", 0))
    pkg_count = int(summary.get("package_count", 0))
    used_cost_vnd = round(float(summary.get("estimated_cost_vnd", 0.0) or 0.0), 2)
    remaining_cost_vnd = round(max(0.0, max_cost_vnd - used_cost_vnd), 2)
    return {
        **summary,
        "estimated_cost_vnd": used_cost_vnd,
        "total_cost_vnd": used_cost_vnd,
        "unit_cost_per_package_vnd": unit_cost_vnd,
        "max_monthly_calls": max_calls,
        "max_monthly_packages": max_packages,
        "max_monthly_cost_vnd": max_cost_vnd,
        "remaining_calls": max(0, max_calls - total_calls),
        "remaining_packages": max(0, max_packages - pkg_count),
        "remaining_cost_vnd": remaining_cost_vnd,
        "is_cost_budget_exhausted": bool(used_cost_vnd >= max_cost_vnd),
        "is_budget_exhausted": bool(
            total_calls >= max_calls or pkg_count >= max_packages or used_cost_vnd >= max_cost_vnd
        ),
    }


# --- Approval & Governance RBAC (CRM-41 / CRM-44 / CRM-58 / CRM-69 / CRM-147) -------------
_CRM40_ROLE_TO_LEGACY = {
    "STAFF": "support_agent",
    "ENGINEER": "technical_approver",
    "MANAGER": "knowledge_steward",
    "ADMIN": "administrator",
}
_viewer_access = _require_role(
    "support_agent", "technical_approver", "knowledge_steward", "administrator"
)
# CRM-147 / REV 02: Technical approval is locked strictly to ENGINEER (`technical_approver`)
# so approval authority matches PDF export verification and prevents 403 export deadlocks.
_approver_access = _require_role("technical_approver")
_rejecter_access = _require_role("technical_approver", "knowledge_steward")
_governance_access = _require_role("knowledge_steward", "administrator")


def _normalize_user_for_legacy_guard(current_user: dict) -> dict:
    normalized_user = dict(current_user)
    raw_role = getattr(normalized_user.get("role"), "value", normalized_user.get("role"))
    role_str = str(raw_role).strip() if raw_role is not None else ""
    normalized_user["role"] = _CRM40_ROLE_TO_LEGACY.get(role_str.upper(), role_str.lower())
    if not normalized_user.get("email"):
        normalized_user["email"] = str(
            normalized_user.get("username") or normalized_user.get("sub") or "anonymous@songnhat.vn"
        )
    return normalized_user


def require_viewer_role(current_user: dict = Depends(get_current_user)) -> dict:
    """Require any authenticated SongNhat user (STAFF, ENGINEER, MANAGER, ADMIN) to view approval state."""
    return _viewer_access(_normalize_user_for_legacy_guard(current_user))


def require_governance_role(current_user: dict = Depends(get_current_user)) -> dict:
    """Require MANAGER (`knowledge_steward`) or ADMIN (`administrator`) for budget & KPI governance endpoints."""
    return _governance_access(_normalize_user_for_legacy_guard(current_user))


def require_approver_role(current_user: dict = Depends(get_current_user)) -> dict:
    """Require ENGINEER (`technical_approver`) to approve technical drafts (REV 02)."""
    return _approver_access(_normalize_user_for_legacy_guard(current_user))


def require_rejecter_role(current_user: dict = Depends(get_current_user)) -> dict:
    """Require ENGINEER or MANAGER (`technical_approver` / `knowledge_steward`) to reject drafts."""
    return _rejecter_access(_normalize_user_for_legacy_guard(current_user))


@router.get("/budget")
async def get_copilot_monthly_budget(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_governance_role),
) -> dict[str, Any]:
    """Return persistent monthly OPS 06 budget & telemetry counters from DB (MANAGER/ADMIN only)."""
    return build_monthly_budget_report(db)


@router.get("/kpi")
@router.get("/stats")
async def get_copilot_kpi_statistics(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_governance_role),
) -> dict[str, Any]:
    """Return Copilot KPI statistics from DB for Dashboard RFP Annex E cards (MANAGER/ADMIN only)."""
    return await compute_copilot_kpi_stats(db=db)


@approval_router.get("/budget")
async def get_copilot_monthly_budget_v1(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_governance_role),
) -> dict[str, Any]:
    """Alias `GET /api/v1/copilot/budget` returning persistent monthly OPS 06 VND cost & call budget counters."""
    return build_monthly_budget_report(db)


class ApproveRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    approved_by: Optional[str] = Field(
        default=None,
        min_length=1,
        validation_alias=AliasChoices("approved_by", "approvedBy", "approver_id", "approverId"),
    )
    draft: Optional[str] = Field(
        default=None,
        min_length=1,
        validation_alias=AliasChoices(
            "draft",
            "edited_draft",
            "editedDraft",
            "approved_text",
            "approvedText",
            "draft_response",
            "draftResponse",
        ),
    )
    intended_recipient: Optional[str] = Field(
        default=None,
        min_length=1,
        validation_alias=AliasChoices(
            "intended_recipient",
            "intendedRecipient",
            "recipient",
            "customer_email",
            "customerEmail",
        ),
    )
    policy_version: Optional[str] = Field(
        default=None,
        min_length=1,
        validation_alias=AliasChoices("policy_version", "policyVersion"),
    )

    @model_validator(mode="after")
    def _validate_non_empty_approve(self) -> "ApproveRequest":
        if not self.approved_by and not self.draft and not self.intended_recipient:
            raise ValueError("At least one of 'approved_by', 'draft', or 'intended_recipient' must be provided")
        return self


class RejectRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    rejection_reason: str = Field(
        ..., min_length=1, validation_alias=AliasChoices("rejection_reason", "rejectionReason", "reason")
    )
    rejected_by: Optional[str] = Field(
        default=None, validation_alias=AliasChoices("rejected_by", "rejectedBy", "reviewer")
    )
    draft: Optional[str] = Field(default=None)


def _to_uuid(ticket_id: str) -> uuid.UUID:
    """Same ticket-id -> UUID mapping used by `copilot_engine` when saving packages."""
    try:
        return uuid.UUID(str(ticket_id))
    except ValueError:
        return uuid.uuid5(uuid.NAMESPACE_DNS, str(ticket_id))


async def _resolve_ticket_uuid_in_session(session: AsyncSession, ticket_id: str) -> uuid.UUID:
    """Resolve `ticket_id` whether it is a UUID string, a Ticket.ticket_number, or a business key."""
    try:
        return uuid.UUID(str(ticket_id))
    except ValueError:
        try:
            from models import Ticket

            t_obj = (
                await session.execute(select(Ticket).where(Ticket.ticket_number == str(ticket_id)))
            ).scalars().first()
            if t_obj is not None:
                return t_obj.id
        except Exception:
            pass
        return uuid.uuid5(uuid.NAMESPACE_DNS, str(ticket_id))


def _infer_hold_reason_code(hold_reason: Optional[str]) -> Optional[str]:
    if not hold_reason:
        return "HOLD_POLICY_TRIGGERED"
    low = hold_reason.lower()
    if "ai_emergency_disabled" in low or "kill-switch" in low or "tắt khẩn" in low:
        return "AI_EMERGENCY_DISABLED"
    if "superseded" in low or "hết hiệu lực" in low or "bị thay thế" in low or "demo-03" in low:
        return "SUPERSEDED_SOURCE_DETECTED"
    if (
        "sơ đồ" in low
        or "bảng thông số" in low
        or "missing diagram" in low
        or "missing spec" in low
        or "demo-04" in low
    ):
        return "MISSING_REQUIRED_TECHNICAL_DATA"
    if (
        "sup-02" in low
        or "tiên quyết" in low
        or "exact_model" in low
        or "firmware" in low
        or "sai model" in low
        or "demo-02" in low
    ):
        return "SUP_02_MISSING_PREREQUISITES"
    if "annex b" in low and "altered procedure" in low:
        return "ANNEX_B_ALTERED_PROCEDURE"
    if "xung đột" in low or "dat 06" in low or "conflicting" in low:
        return "CONFLICTING_SOURCES"
    if "chi phí" in low or "vnd" in low or "cost" in low:
        return "COST_BUDGET_EXHAUSTED"
    if (
        "ngân sách" in low
        or "budget" in low
        or "lượt gọi/tháng" in low
        or "gói hỗ trợ/tháng" in low
    ):
        return "BUDGET_EXHAUSTED"
    if "2 lượt gọi" in low or "model calls" in low:
        return "PACKAGE_CALL_CAP_EXCEEDED"
    if "8,000" in low or "8000" in low or "ngữ cảnh" in low or "context" in low:
        return "CONTEXT_CAP_EXCEEDED"
    if "1,200" in low or "output" in low:
        return "OUTPUT_CAP_EXCEEDED"
    if "timeout" in low:
        return "PROVIDER_TIMEOUT"
    if "provider" in low:
        return "PROVIDER_UNAVAILABLE"
    return "HOLD_POLICY_TRIGGERED"


def _resolve_package_procedural_metadata(
    pkg_proc_meta: Any, draft_text: str
) -> Optional[dict[str, Any]]:
    """Return complete procedural_metadata dict from persisted JSON or signed snippet tag."""
    if isinstance(pkg_proc_meta, dict) and pkg_proc_meta:
        meta = dict(pkg_proc_meta)
        snippet_id = str(meta.get("snippet_id") or "").strip()
        if snippet_id and snippet_id in PROCEDURAL_WHITELIST:
            canonical = build_procedural_metadata(PROCEDURAL_WHITELIST[snippet_id])
            # Preserve persisted signature_hash if tampered/custom, otherwise hydrate missing fields
            for key, val in canonical.items():
                meta.setdefault(key, val)
            if meta.get("signature_hash") == canonical["signature_hash"]:
                meta["signature_verified"] = canonical["signature_verified"]
            else:
                meta["signature_verified"] = False
        return meta

    tag_match = re.search(r"\[snippet_id\s*:\s*([A-Za-z0-9._-]+)\]", draft_text or "", re.IGNORECASE)
    if tag_match:
        snippet_id = tag_match.group(1).strip()
        entry = PROCEDURAL_WHITELIST.get(snippet_id)
        if entry is not None:
            return build_procedural_metadata(entry)
    return None


def _normalize_approval_status(raw_status: Optional[str]) -> str:
    upper = (raw_status or "PENDING").strip().upper()
    if upper in {"PENDING", "APPROVED", "REJECTED"}:
        return upper
    return "PENDING"


DB_PERSIST_TIMEOUT_SECONDS = 5.0


async def _load_approval_from_db(
    ticket_id: str,
    db: Optional[AsyncSession] = None,
    current_user: Optional[dict[str, Any]] = None,
) -> Optional[dict[str, Any]]:
    """Fetch the latest `CopilotPackage` row for `ticket_id` if available (fails closed 503 on revocation error)."""
    try:
        from models import CopilotPackage, Ticket

        async def _query(session: AsyncSession) -> tuple[Optional[CopilotPackage], Optional[Ticket], dict[str, Any]]:
            pkg_id = await _resolve_ticket_uuid_in_session(session, ticket_id)
            stmt = (
                select(CopilotPackage)
                .where(CopilotPackage.ticket_id == pkg_id)
                .order_by(CopilotPackage.updated_at.desc(), CopilotPackage.created_at.desc())
            )
            pkg_row = (await session.execute(stmt)).scalars().first()
            ticket_row = (await session.execute(select(Ticket).where(Ticket.id == pkg_id))).scalars().first()
            source_check: dict[str, Any] = {
                "forbidden_403": None,
                "drifted_sources": [],
                "extra_source_ids": [],
                "superseded_sources": [],
                "live_passages_by_id": {},
            }
            if pkg_row is not None and (
                getattr(pkg_row, "citations", None) or getattr(pkg_row, "source_versions", None)
            ):
                source_check = await ticket_repository.inspect_live_source_integrity(
                    session,
                    getattr(pkg_row, "citations", None),
                    getattr(pkg_row, "source_versions", None),
                )
            return pkg_row, ticket_row, source_check

        if db is not None:
            pkg, ticket_row, source_check = await _query(db)
        else:
            import app.main as app_main

            await app_main.ensure_db_initialized()
            async with app_main.AsyncSessionLocal() as session:
                pkg, ticket_row, source_check = await _query(session)

        # Uniform case/user revocation & scope check (SEC 01 / SEC 04)
        candidate_case_ids = [
            cid
            for cid in dict.fromkeys(
                [
                    str(ticket_id),
                    str(getattr(ticket_row, "id", "") or "") if ticket_row is not None else "",
                    str(getattr(ticket_row, "ticket_number", "") or "") if ticket_row is not None else "",
                ]
            )
            if cid
        ]
        for cid in candidate_case_ids:
            if revocation_repository.is_case_revoked(cid):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"Access to case '{cid}' has been revoked",
                )
        if current_user is not None:
            normalized_caller = _normalize_user_for_legacy_guard(current_user)
            allowed_cases = normalized_caller.get("allowed_cases")
            if allowed_cases is not None and candidate_case_ids:
                effective_case_id = next(
                    (cid for cid in candidate_case_ids if cid in allowed_cases),
                    candidate_case_ids[0],
                )
            else:
                effective_case_id = candidate_case_ids[0] if candidate_case_ids else str(ticket_id)
            effective_account_id = (
                (getattr(ticket_row, "account_id", None) or getattr(ticket_row, "account_key", None))
                if ticket_row is not None
                else None
            )
            auth_service.verify_retrieval_access(
                normalized_caller,
                case_id=effective_case_id,
                account_id=effective_account_id,
            )

        if pkg is None:
            return None

        status_upper = _normalize_approval_status(pkg.approval_status)
        reviewed_iso = pkg.reviewed_at.isoformat() if pkg.reviewed_at else None
        raw_draft_text = pkg.draft_response or pkg.draft or ""
        draft_text = strip_internal_citation_tags(raw_draft_text)
        pkg_status_upper = str(pkg.package_status or "COMPLETED").strip().upper()

        fallback_source = ""
        if ticket_row is not None:
            fallback_source = " ".join(
                part.strip()
                for part in (getattr(ticket_row, "subject", None) or "", getattr(ticket_row, "description", None) or "")
                if part and part.strip()
            )
        if not fallback_source:
            fallback_source = pkg.case_summary or pkg.hold_reason or ""

        hold_reason_code = getattr(pkg, "hold_reason_code", None)
        if pkg_status_upper == "HOLD" and not hold_reason_code:
            hold_reason_code = _infer_hold_reason_code(pkg.hold_reason)

        manual_fallback = getattr(pkg, "manual_fallback", None)
        if pkg_status_upper == "HOLD":
            manual_fallback = _normalize_manual_fallback(manual_fallback, fallback_source)

        model_version = getattr(pkg, "model_version", None) or DEFAULT_MODEL_VERSION
        prompt_version = getattr(pkg, "prompt_version", None) or DEFAULT_PROMPT_VERSION
        proc_meta = _resolve_package_procedural_metadata(
            getattr(pkg, "procedural_metadata", None), draft_text
        )

        expiry_anchor = (
            getattr(pkg, "reviewed_at", None)
            or getattr(pkg, "updated_at", None)
            or getattr(pkg, "created_at", None)
        )
        expired, exp_dt = (
            ticket_repository.is_approval_expired(
                getattr(pkg, "approval_expires_at", None),
                expiry_anchor,
            )
            if status_upper == "APPROVED"
            else (False, ticket_repository.ensure_utc(getattr(pkg, "approval_expires_at", None)))
        )
        inv_reason = getattr(pkg, "invalidation_reason", None)
        # CRM-147 / SEC 04 / REV 07: Always check revocation store for cited sources (never `except: pass`; fail-closed 503)
        cited_sids: list[str] = []
        for cit in list(pkg.citations or []):
            if not isinstance(cit, dict):
                continue
            for key in ("passage_id", "source_id", "id", "document_code"):
                sid = str(cit.get(key) or "").strip()
                if sid and sid not in cited_sids:
                    cited_sids.append(sid)
        for sid in list((getattr(pkg, "source_versions", None) or {}).keys()):
            sid_clean = str(sid or "").strip()
            if sid_clean and sid_clean not in cited_sids:
                cited_sids.append(sid_clean)
        for sid in cited_sids:
            if revocation_repository.is_source_revoked(sid):
                if not inv_reason:
                    inv_reason = f"Phê duyệt bị vô hiệu hóa do nguồn trích dẫn '{sid}' đã bị thu hồi (REV 07)."
                break

        drifted_sources = list(source_check.get("drifted_sources") or [])
        superseded_sources = list(source_check.get("superseded_sources") or [])
        live_passages_by_id = dict(source_check.get("live_passages_by_id") or {})
        if status_upper == "APPROVED" and not inv_reason:
            if source_check.get("forbidden_403"):
                inv_reason = str(source_check["forbidden_403"])
            elif drifted_sources:
                inv_reason = "SOURCE_VERSION_CHANGED"

        is_hazard_ticket = (
            bool(getattr(ticket_row, "is_hazard_escalated", False)) if ticket_row is not None else False
        )
        if not is_hazard_ticket and isinstance(proc_meta, dict):
            esc_obj = proc_meta.get("emergency_escalation")
            if isinstance(esc_obj, dict) and esc_obj.get("is_hazard_escalated") is True:
                is_hazard_ticket = True

        unresolved_placeholders = find_unresolved_placeholders(draft_text)
        is_valid = bool(status_upper == "APPROVED" and not expired and not inv_reason and not is_hazard_ticket)
        ret_ms = getattr(pkg, "retrieval_latency_ms", None)
        gen_ms = getattr(pkg, "generation_latency_ms", None)
        tot_ms = getattr(pkg, "latency_ms", None)
        tok_usage = dict(getattr(pkg, "token_usage", None) or {})
        g_score = getattr(pkg, "grounding_score", None)
        payload = {
            "ticket_id": str(ticket_id),
            "intent": pkg.intent or "TECHNICAL_ESCALATION",
            "case_summary": pkg.case_summary,
            "internal_summary": pkg.case_summary,
            "draft": draft_text,
            "customer_draft": draft_text,
            "draft_response": draft_text,
            "citations": list(pkg.citations or []),
            "missing_facts": list(pkg.missing_facts or []),
            "next_step": pkg.next_step,
            "status": pkg_status_upper,
            "hold_reason": pkg.hold_reason,
            "hold_reason_code": hold_reason_code,
            "manual_fallback": manual_fallback,
            "model_version": model_version,
            "prompt_version": prompt_version,
            "token_usage": tok_usage,
            "retrieval_latency_ms": ret_ms,
            "generation_latency_ms": gen_ms,
            "latency_ms": tot_ms,
            "estimated_cost_vnd": float(getattr(pkg, "estimated_cost_vnd", None) or 0.0),
            "grounding_score": g_score,
            "conflicting_references": list(
                (manual_fallback or {}).get("conflicting_references", [])
                if isinstance(manual_fallback, dict)
                else []
            ),
            "procedural_metadata": proc_meta,
            "whitelist_verification": proc_meta,
            "is_hazard_escalated": is_hazard_ticket,
            "approval_status": status_upper,
            "rejection_reason": pkg.review_note if status_upper == "REJECTED" else None,
            "approved_by": pkg.reviewed_by if status_upper == "APPROVED" else None,
            "approved_at": reviewed_iso if status_upper == "APPROVED" else None,
            "rejected_by": pkg.reviewed_by if status_upper == "REJECTED" else None,
            "rejected_at": reviewed_iso if status_upper == "REJECTED" else None,
            "intended_recipient": getattr(pkg, "intended_recipient", None),
            "approved_text_hash": getattr(pkg, "approved_text_hash", None),
            "source_versions": dict(getattr(pkg, "source_versions", None) or {}),
            "policy_version": getattr(pkg, "policy_version", None),
            "approval_expires_at": exp_dt.isoformat() if exp_dt else None,
            "is_approval_expired": bool(status_upper == "APPROVED" and expired),
            "invalidation_reason": inv_reason,
            "drifted_sources": drifted_sources,
            "unresolved_placeholders": unresolved_placeholders,
            "is_approval_valid": is_valid,
            "can_export": bool(is_valid and not unresolved_placeholders and not is_hazard_ticket),
            "outcome_status": ticket_repository.normalize_outcome_status(
                getattr(pkg, "outcome_status", None)
            ),
            "outcome_evidence": dict(getattr(pkg, "outcome_evidence", None) or {}),
        }
        return _normalize_package_response_payload(
            payload,
            ticket_hint=fallback_source,
            live_passages_by_id=live_passages_by_id,
            extra_superseded_sources=superseded_sources,
        )
    except HTTPException:
        raise
    except (
        auth_service.PolicyServiceUnavailableError,
        revocation_repository.RevocationStoreUnavailableError,
    ) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except (auth_service.AccessRevokedError, auth_service.InsufficientScopeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc
    except Exception as exc:
        logger.debug("Could not load copilot_packages for %s: %s", ticket_id, exc)
        return None


async def _persist_decision(
    ticket_id: str,
    *,
    approved: bool,
    reviewer: str,
    reason: Optional[str],
    reviewed_at: Optional[datetime] = None,
    draft: Optional[str] = None,
    intended_recipient: Optional[str] = None,
    policy_version: Optional[str] = None,
    db: Optional[AsyncSession] = None,
) -> tuple[bool, dict[str, Any]]:
    """Best-effort DB update; never blocks the API longer than DB_PERSIST_TIMEOUT_SECONDS."""
    try:
        return await asyncio.wait_for(
            _persist_decision_inner(
                ticket_id,
                approved=approved,
                reviewer=reviewer,
                reason=reason,
                reviewed_at=reviewed_at,
                draft=draft,
                intended_recipient=intended_recipient,
                policy_version=policy_version,
                db=db,
            ),
            timeout=DB_PERSIST_TIMEOUT_SECONDS,
        )
    except asyncio.TimeoutError:
        logger.warning("Persisting approval decision for %s timed out (DB unreachable?)", ticket_id)
        return False, {}


async def _persist_decision_inner(
    ticket_id: str,
    *,
    approved: bool,
    reviewer: str,
    reason: Optional[str],
    reviewed_at: Optional[datetime] = None,
    draft: Optional[str] = None,
    intended_recipient: Optional[str] = None,
    policy_version: Optional[str] = None,
    db: Optional[AsyncSession] = None,
) -> tuple[bool, dict[str, Any]]:
    """Best-effort DB update of `copilot_packages` (+ ticket status & REV 02/05 bindings)."""
    try:
        from models import CopilotPackage, KnowledgePassage, Ticket

        ts = reviewed_at or datetime.now(timezone.utc)

        async def _apply(session: AsyncSession) -> tuple[bool, dict[str, Any]]:
            pkg_id = await _resolve_ticket_uuid_in_session(session, ticket_id)
            pkg = (
                await session.execute(
                    select(CopilotPackage)
                    .where(CopilotPackage.ticket_id == pkg_id)
                    .order_by(CopilotPackage.updated_at.desc(), CopilotPackage.created_at.desc())
                )
            ).scalars().first()
            if pkg is None:
                return False, {}
            ticket = (await session.execute(select(Ticket).where(Ticket.id == pkg_id))).scalars().first()

            pkg.approval_status = "APPROVED" if approved else "REJECTED"
            pkg.reviewed_by = reviewer
            pkg.reviewed_at = ts
            pkg.review_note = None if approved else reason
            if draft:
                clean_draft = strip_internal_citation_tags(draft)
                pkg.draft = clean_draft
                pkg.draft_response = clean_draft
            elif approved:
                clean_existing = strip_internal_citation_tags(pkg.draft_response or pkg.draft or "")
                pkg.draft = clean_existing
                pkg.draft_response = clean_existing

            meta_out: dict[str, Any] = {}
            if approved:
                if intended_recipient and ticket is not None and not getattr(ticket, "intended_recipient", None):
                    ticket.intended_recipient = intended_recipient.strip()
                locked_recipient = (
                    (intended_recipient or "").strip()
                    or ticket_repository.resolve_ticket_recipient(ticket)
                    or str(ticket_id)
                )
                effective_customer_text = _public_text(pkg.draft_response or pkg.draft or "")
                locked_hash = ticket_repository.compute_text_sha256(effective_customer_text)
                synced_citations, locked_sources = await ticket_repository.sync_citations_and_source_versions(
                    session, pkg.citations
                )

                locked_policy = (policy_version or "").strip() or ticket_repository.get_current_policy_version()
                expires_dt = ticket_repository.compute_approval_expiry(ts)

                pkg.citations = synced_citations
                pkg.intended_recipient = locked_recipient
                pkg.approved_text_hash = locked_hash
                pkg.source_versions = locked_sources
                pkg.policy_version = locked_policy
                pkg.approval_expires_at = expires_dt
                pkg.invalidation_reason = None
                pkg.outcome_status = OutcomeStatusEnum.APPROVED.value
                pkg.outcome_evidence = ticket_repository.build_outcome_transition_evidence(
                    pkg.outcome_evidence,
                    new_status=OutcomeStatusEnum.APPROVED.value,
                    actor=reviewer,
                    timestamp=ts.isoformat(),
                )
                meta_out = {
                    "citations": synced_citations,
                    "intended_recipient": locked_recipient,
                    "approved_text_hash": locked_hash,
                    "source_versions": locked_sources,
                    "policy_version": locked_policy,
                    "approval_expires_at": expires_dt.isoformat(),
                    "invalidation_reason": None,
                    "outcome_status": pkg.outcome_status,
                    "outcome_evidence": pkg.outcome_evidence,
                }
            else:
                pkg.approval_expires_at = None
                pkg.approved_text_hash = None
                pkg.invalidation_reason = None
                pkg.outcome_status = OutcomeStatusEnum.DRAFT.value
                pkg.outcome_evidence = ticket_repository.build_outcome_transition_evidence(
                    pkg.outcome_evidence,
                    new_status=OutcomeStatusEnum.DRAFT.value,
                    actor=reviewer,
                    timestamp=ts.isoformat(),
                    note=reason,
                )
                meta_out = {
                    "approval_expires_at": None,
                    "invalidation_reason": None,
                    "outcome_status": pkg.outcome_status,
                    "outcome_evidence": pkg.outcome_evidence,
                }

            if ticket is not None:
                # CRM-147 / REV 05: Approval is decoupled from ticket resolution (never auto-set RESOLVED).
                if approved:
                    ticket.assigned_to = reviewer
                elif str(getattr(ticket, "status", "") or "").upper() == "OPEN":
                    ticket.status = "IN_PROGRESS"
                ticket.updated_at = ts
            await session.commit()
            return True, meta_out

        if db is not None:
            return await _apply(db)

        import app.main as app_main

        await app_main.ensure_db_initialized()
        async with app_main.AsyncSessionLocal() as session:
            return await _apply(session)
    except Exception as exc:  # DB not available (e.g. CRM-44 standalone run)
        logger.warning("Could not persist approval decision for %s: %s", ticket_id, exc)
        return False, {}


async def get_approval_state(
    ticket_id: str,
    db: Optional[AsyncSession] = None,
    current_user: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Return Copilot draft, citations, approval_status, rejection_reason, and BPMN status (CRM-58 / CRM-147)."""
    if not revocation_repository.is_authoritative_check_available():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authoritative authorization service unavailable; failing closed",
        )
    try:
        if revocation_repository.is_case_revoked(str(ticket_id)):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access to case '{ticket_id}' has been revoked",
            )
    except revocation_repository.RevocationStoreUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    record = await _load_approval_from_db(ticket_id, db=db, current_user=current_user)
    if record is None:
        cached = _APPROVAL_CACHE.get(str(ticket_id))
        if cached is not None:
            cached_copy = dict(cached)
            try:
                for cit in list(cached_copy.get("citations") or []):
                    if not isinstance(cit, dict):
                        continue
                    for ckey in ("passage_id", "source_id", "id", "document_code"):
                        sid = str(cit.get(ckey) or "").strip()
                        if sid and revocation_repository.is_source_revoked(sid):
                            if not cached_copy.get("invalidation_reason"):
                                cached_copy["invalidation_reason"] = (
                                    f"Phê duyệt bị vô hiệu hóa do nguồn trích dẫn '{sid}' đã bị thu hồi (REV 07)."
                                )
                            cached_copy["is_approval_valid"] = False
                            cached_copy["can_export"] = False
                            break
            except revocation_repository.RevocationStoreUnavailableError as exc:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail=str(exc),
                ) from exc
            record = _normalize_package_response_payload(cached_copy)

    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No Copilot approval package found for ticket '{ticket_id}'",
        )

    proc = await get_process_status(str(ticket_id))
    record["process_status"] = proc["status"] if proc else None
    record["process_instance_id"] = (
        proc.get("process_instance_id")
        if proc
        else (
            (record.get("emergency_escalation") or {}).get("process_instance_id")
            if isinstance(record.get("emergency_escalation"), dict)
            else None
        )
    )
    return record


async def _review(
    ticket_id: str,
    *,
    approved: bool,
    reviewer: str,
    reason: Optional[str],
    draft: Optional[str] = None,
    intended_recipient: Optional[str] = None,
    policy_version: Optional[str] = None,
    db: Optional[AsyncSession] = None,
) -> dict[str, Any]:
    record = await _load_approval_from_db(ticket_id, db=db) or _APPROVAL_CACHE.get(str(ticket_id))
    if record and record.get("status") == "HOLD":
        raise HTTPException(status_code=409, detail="Copilot package is on hold")
    if approved:
        existing_draft_text = (record.get("draft_response") or record.get("draft") or "") if record else ""
        final_draft_text = draft if draft is not None else existing_draft_text
        if record:
            enforce_whitelist_approval_integrity(
                final_draft=final_draft_text,
                procedural_metadata=record.get("procedural_metadata") or record.get("whitelist_verification"),
                existing_draft=existing_draft_text,
            )
        if final_draft_text:
            enforce_no_unresolved_placeholders(final_draft_text, stage="approve")
    reviewed_dt = datetime.now(timezone.utc)
    reviewed_iso = reviewed_dt.isoformat()

    is_reapproval_after_invalidation = bool(
        record
        and (
            record.get("invalidation_reason")
            or record.get("is_approval_expired")
        )
    )

    try:
        process = await complete_human_approval(
            ticket_id,
            approved=approved,
            reviewer=reviewer,
            reason=reason,
            approved_at=reviewed_iso,
        )
    except ProcessAlreadyReviewedError as exc:
        if not is_reapproval_after_invalidation:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
        process = await get_process_status(str(ticket_id))

    raw_persist = await _persist_decision(
        ticket_id,
        approved=approved,
        reviewer=reviewer,
        reason=reason,
        reviewed_at=reviewed_dt,
        draft=draft,
        intended_recipient=intended_recipient,
        policy_version=policy_version,
        db=db,
    )
    if isinstance(raw_persist, tuple):
        persisted, persisted_meta = raw_persist
    else:
        persisted, persisted_meta = bool(raw_persist), {}
    decision = "APPROVED" if approved else "REJECTED"
    default_expires_iso = (
        persisted_meta.get("approval_expires_at")
        or (ticket_repository.compute_approval_expiry(reviewed_dt).isoformat() if approved else None)
    )
    effective_outcome = persisted_meta.get(
        "outcome_status",
        OutcomeStatusEnum.APPROVED.value if approved else OutcomeStatusEnum.DRAFT.value,
    )

    key = str(ticket_id)
    if key in _APPROVAL_CACHE or process is not None:
        entry = _APPROVAL_CACHE.setdefault(
            key,
            {
                "ticket_id": key,
                "intent": (process or {}).get("intent", "TECHNICAL_ESCALATION"),
                "draft": draft or "",
                "draft_response": draft or "",
                "citations": [],
                "missing_facts": [],
                "next_step": None,
            },
        )
        if draft:
            entry["draft"] = draft
            entry["draft_response"] = draft
        entry["approval_status"] = decision
        entry["outcome_status"] = effective_outcome
        entry["invalidation_reason"] = None
        entry["approval_expires_at"] = default_expires_iso
        if approved:
            entry["approved_by"] = reviewer
            entry["approved_at"] = reviewed_iso
            entry["rejection_reason"] = None
            if "citations" in persisted_meta:
                entry["citations"] = list(persisted_meta["citations"])
            if "source_versions" in persisted_meta:
                entry["source_versions"] = dict(persisted_meta["source_versions"])
            entry["intended_recipient"] = persisted_meta.get("intended_recipient") or intended_recipient or key
            entry["approved_text_hash"] = persisted_meta.get("approved_text_hash") or ticket_repository.compute_text_sha256(
                _public_text(entry.get("draft_response") or entry.get("draft") or "")
            )
            entry["policy_version"] = persisted_meta.get("policy_version") or policy_version or ticket_repository.get_current_policy_version()
        else:
            entry["rejected_by"] = reviewer
            entry["rejected_at"] = reviewed_iso
            entry["rejection_reason"] = reason

    body: dict[str, Any] = {
        "ticket_id": ticket_id,
        "status": decision,
        "approval_status": decision,
        "persisted": persisted,
        "process_status": process["status"] if process else None,
        "process_instance_id": process.get("process_instance_id") if process else None,
        "outcome_status": effective_outcome,
        "invalidation_reason": None,
        "approval_expires_at": default_expires_iso,
    }
    if approved:
        body["approved_by"] = reviewer
        body["approved_at"] = reviewed_iso
        body["rejection_reason"] = None
        body["intended_recipient"] = persisted_meta.get("intended_recipient") or intended_recipient
        body["approved_text_hash"] = persisted_meta.get("approved_text_hash")
        body["source_versions"] = persisted_meta.get("source_versions", {})
        if "citations" in persisted_meta:
            body["citations"] = persisted_meta["citations"]
        body["policy_version"] = persisted_meta.get("policy_version") or policy_version or ticket_repository.get_current_policy_version()
    else:
        body["rejected_by"] = reviewer
        body["rejected_at"] = reviewed_iso
        body["rejection_reason"] = reason
    return body


@approval_router.get("/kpi")
async def get_copilot_kpi_v1_alias(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_governance_role),
) -> dict[str, Any]:
    """v1 alias returning Copilot KPI statistics from DB (MANAGER/ADMIN only)."""
    return await compute_copilot_kpi_stats(db=db)


@approval_router.get("/{ticket_id}/approval")
async def get_copilot_approval(
    ticket_id: str,
    response: Response,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_viewer_role),
) -> dict[str, Any]:
    """Return draft, citations, approval_status, and rejection_reason for `ticket_id` (CRM-58)."""
    response.headers["Cache-Control"] = "no-store"
    return await get_approval_state(ticket_id, db=db, current_user=current_user)


@approval_router.patch("/{ticket_id}/approve")
async def approve_copilot_draft(
    ticket_id: str,
    payload: ApproveRequest,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_approver_role),
) -> dict[str, Any]:
    """APPROVED + `approved_by` + `approved_at` + REV 02 bindings; transitions Camunda User Task to `RESOLVED`."""
    reviewer = payload.approved_by or current_user.get("email") or "unknown"
    return await _review(
        ticket_id,
        approved=True,
        reviewer=reviewer,
        reason=None,
        draft=payload.draft,
        intended_recipient=payload.intended_recipient,
        policy_version=payload.policy_version,
        db=db,
    )


@approval_router.patch("/{ticket_id}/reject")
async def reject_copilot_draft(
    ticket_id: str,
    payload: RejectRequest,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_rejecter_role),
) -> dict[str, Any]:
    """REJECTED + `rejection_reason`; transitions Camunda User Task to `REJECTED`."""
    reviewer = payload.rejected_by or current_user.get("email") or "unknown"
    return await _review(
        ticket_id,
        approved=False,
        reviewer=reviewer,
        reason=payload.rejection_reason,
        draft=payload.draft,
        db=db,
    )


# --- Official customer response export (CRM-59 / CRM-60) ------------------------------
_export_access = require_role("support_agent", "technical_approver", "administrator")


def _export_user(current_user: dict = Depends(get_current_user)) -> dict:
    return _export_access(_normalize_user_for_legacy_guard(current_user))


_INTERNAL_PASSAGE_TOKEN = (
    r"(?:\[(?:passage_id|ref|snippet_id)\s*:\s*[^\]]*\]|\b(?:passage_id|snippet_id)\s*[=:]\s*[A-Za-z0-9._-]+)"
)

_DOUBLE_BRACE_PLACEHOLDER_RE = re.compile(r"\{\{[^{}\r\n]+\}\}")
_ANGLE_PLACEHOLDER_RE = re.compile(r"<(?:\.\.\.|[A-Za-zÀ-ỹ_][A-Za-zÀ-ỹ0-9 _./-]{1,48})>")
_BRACKET_CANDIDATE_RE = re.compile(r"\[([^\]\r\n]{1,60})\]")
_STANDALONE_PLACEHOLDER_RE = re.compile(
    r"(?<![A-Za-z0-9_À-ỹ])(?:TODO|TBD|XXX)(?![A-Za-z0-9_À-ỹ])",
    re.IGNORECASE,
)
_NUMERIC_BRACKET_RE = re.compile(r"^\d+(?:\s*[,–-]\s*\d+)*$")
_ELLIPSIS_OR_BLANK_RE = re.compile(r"^(?:\.{2,}|…+|_+|-{3,})$")

_SAFE_BRACKET_LOWER = frozenset(
    {
        "đã ẩn",
        "da an",
        "ok",
        "dc",
        "ac",
        "igbt",
        "plc",
        "vfd",
        "hmi",
        "pid",
        "emc",
        "stop",
        "run",
        "reset",
        "led",
        "lcd",
        "usb",
        "tcp",
        "udp",
        "rtu",
        "rpm",
        "vdc",
        "vac",
        "pwm",
        "sto",
        "cpu",
        "ram",
        "rom",
        "ntc",
        "ptc",
        "nc",
        "no",
        "pe",
        "gnd",
        "com",
        "on",
        "off",
        "auto",
        "man",
        "hand",
        "local",
        "remote",
        "fault",
        "alarm",
        "warn",
        "info",
        "note",
        "cảnh báo",
        "chú ý",
        "lưu ý",
        "v",
        "a",
        "ma",
        "kw",
        "mw",
        "w",
        "hz",
        "khz",
        "mhz",
        "nm",
        "bar",
        "pa",
        "kpa",
        "mpa",
        "mm",
        "cm",
        "m",
        "ms",
        "s",
        "min",
        "h",
        "°c",
        "c",
        "%",
        "ω",
        "ohm",
        "kω",
        "mω",
        "μf",
        "uf",
        "mh",
        "db",
    }
)

_BRACKET_PLACEHOLDER_KEYWORDS = (
    "placeholder",
    "todo",
    "tbd",
    "xxx",
    "tbc",
    "tên khách hàng",
    "ten khach hang",
    "khách hàng",
    "khach hang",
    "customer",
    "client",
    "model",
    "serial",
    "số điện thoại",
    "so dien thoai",
    "địa chỉ",
    "dia chi",
    "công ty",
    "cong ty",
    "họ tên",
    "ho ten",
    "người nhận",
    "nguoi nhan",
    "recipient",
    "ngày",
    "date",
    "insert",
    "fill",
    "replace",
    "điền",
    "dien",
    "nhập",
    "nhap",
    "thay thế",
    "thay the",
    "chèn",
    "chen",
    "bổ sung",
    "bo sung",
    "mã thiết bị",
    "mã sản phẩm",
    "mã lỗi",
    "tên thiết bị",
    "tên sản phẩm",
    "email",
    "phone",
    "company",
    "blank",
    "empty",
)


def _is_bracket_placeholder(inner_raw: str) -> bool:
    inner = inner_raw.strip()
    if not inner:
        return True
    low = inner.lower()
    if low in _SAFE_BRACKET_LOWER:
        return False
    if low.startswith(("snippet_id:", "passage_id:", "ref:")):
        return False
    if _NUMERIC_BRACKET_RE.match(inner):
        return False
    if _ELLIPSIS_OR_BLANK_RE.match(inner):
        return True
    if any(kw in low for kw in _BRACKET_PLACEHOLDER_KEYWORDS):
        return True
    # Valid technical alphanumeric codes with digits (e.g. [E001], [F0001], [ACS580], [M3BP], [P3.05], [IP55])
    if any(ch.isdigit() for ch in inner):
        return False
    # All-uppercase multi-char template slot without digits (e.g. [MÃ HỢP ĐỒNG], [TEN_NV])
    letters = [ch for ch in inner if ch.isalpha()]
    if len(letters) >= 3 and inner == inner.upper():
        return True
    return False


def find_unresolved_placeholders(value: Any) -> list[str]:
    """Deterministically detect unresolved customer-facing placeholders (CRM-105 / OPS 07 / SUP 07).

    Detects: `{{...}}`, `[TÊN KHÁCH HÀNG]`, `[MODEL]`, `[...]`, `<placeholder>`, `<...>`, `TODO`, `TBD`, `XXX`.
    Preserves valid engineering tokens (e.g. F0001, E001, ACS580, M3BP, electrical units, comparisons `I < 10A`).
    """
    sanitized = _public_text(value)
    if not sanitized:
        return []

    found: list[str] = []
    seen: set[str] = set()

    def _add(token: str) -> None:
        cleaned = token.strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            found.append(cleaned)

    for match in _DOUBLE_BRACE_PLACEHOLDER_RE.finditer(sanitized):
        _add(match.group(0))

    for match in _ANGLE_PLACEHOLDER_RE.finditer(sanitized):
        _add(match.group(0))

    for match in _BRACKET_CANDIDATE_RE.finditer(sanitized):
        if _is_bracket_placeholder(match.group(1)):
            _add(match.group(0))

    for match in _STANDALONE_PLACEHOLDER_RE.finditer(sanitized):
        _add(match.group(0))

    return found


def enforce_no_unresolved_placeholders(value: Any, *, stage: str = "export") -> None:
    """Block approval or PDF export with HTTP 409 Conflict if unresolved placeholders remain (CRM-105)."""
    unresolved = find_unresolved_placeholders(value)
    if unresolved:
        action_label = "phê duyệt" if stage == "approve" else "xuất PDF gửi khách"
        joined = ", ".join(unresolved)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"OPS 07 / SUP 07: Không thể {action_label} vì bản nháp còn placeholder chưa điền: "
                f"{joined}. Vui lòng điền đầy đủ thông tin trước khi tiếp tục."
            ),
        )


def _public_text(value: Any) -> str:
    """Remove internal identifiers and control characters before customer export."""
    text_value = str(value or "")
    text_value = re.sub(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", "[đã ẩn]", text_value)
    text_value = re.sub(
        r"(?im)^.*(?:system\s*prompt|internal\s*notes?|ghi chú nội bộ|prompt hệ thống).*$",
        "[đã ẩn]",
        text_value,
    )
    # Strip internal passage/reference IDs (CRM-84) without leaving stray punctuation/spaces.
    text_value = re.sub(
        rf"[ \t]*(?:[,;]\s*)?\(\s*{_INTERNAL_PASSAGE_TOKEN}(?:\s*[,;]\s*{_INTERNAL_PASSAGE_TOKEN})*\s*\)",
        "",
        text_value,
        flags=re.IGNORECASE,
    )
    text_value = re.sub(
        rf"(\()\s*{_INTERNAL_PASSAGE_TOKEN}\s*[,;]\s*",
        r"\1",
        text_value,
        flags=re.IGNORECASE,
    )
    text_value = re.sub(rf"\s*[,;]\s*{_INTERNAL_PASSAGE_TOKEN}", "", text_value, flags=re.IGNORECASE)
    text_value = re.sub(rf"[ \t]+{_INTERNAL_PASSAGE_TOKEN}", "", text_value, flags=re.IGNORECASE)
    text_value = re.sub(rf"(?m)^{_INTERNAL_PASSAGE_TOKEN}[ \t]*", "", text_value, flags=re.IGNORECASE)
    text_value = re.sub(_INTERNAL_PASSAGE_TOKEN, "", text_value, flags=re.IGNORECASE)
    text_value = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text_value)
    return text_value.strip()


def _citation_public_fields(citation: Any) -> dict[str, str]:
    """Whitelist customer-safe evidence fields; never serialize arbitrary metadata."""
    if not isinstance(citation, dict):
        return {}
    aliases = {
        "document": ("document_name", "document_title", "title"),
        "document_code": ("document_code", "code"),
        "section": ("section", "section_name", "section_number"),
        "version": ("version",),
        "status": ("status",),
        "page": ("page_number", "page"),
        "evidence": ("excerpt", "snippet", "content_snippet", "passage_content", "content"),
        "url": ("url", "source_url"),
    }
    result: dict[str, str] = {}
    for output_key, keys in aliases.items():
        for key in keys:
            value = citation.get(key)
            if value not in (None, ""):
                if output_key == "url" and not str(value).lower().startswith(("https://", "http://")):
                    continue
                result[output_key] = _public_text(value)
                break
    return result


def _register_unicode_pdf_fonts() -> tuple[str, str]:
    """Register Unicode regular/bold/italic font family for crisp Vietnamese PDF rendering (CRM-114)."""
    import os
    from pathlib import Path
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    assets_fonts_dir = Path(__file__).resolve().parents[2] / "assets" / "fonts"
    font_families: list[tuple[str, str, str, str]] = [
        (
            str(assets_fonts_dir / "DejaVuSans.ttf"),
            str(assets_fonts_dir / "DejaVuSans-Bold.ttf"),
            str(assets_fonts_dir / "DejaVuSans-Oblique.ttf"),
            str(assets_fonts_dir / "DejaVuSans-BoldOblique.ttf"),
        ),
        (
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-BoldOblique.ttf",
        ),
        (
            "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
            "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
            "/usr/share/fonts/truetype/noto/NotoSans-Italic.ttf",
            "/usr/share/fonts/truetype/noto/NotoSans-BoldItalic.ttf",
        ),
        (
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Italic.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-BoldItalic.ttf",
        ),
        (
            "C:/Windows/Fonts/arial.ttf",
            "C:/Windows/Fonts/arialbd.ttf",
            "C:/Windows/Fonts/ariali.ttf",
            "C:/Windows/Fonts/arialbi.ttf",
        ),
        (
            "C:/Windows/Fonts/tahoma.ttf",
            "C:/Windows/Fonts/tahomabd.ttf",
            "C:/Windows/Fonts/tahoma.ttf",
            "C:/Windows/Fonts/tahomabd.ttf",
        ),
        (
            "/System/Library/Fonts/Supplemental/Arial.ttf",
            "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
            "/System/Library/Fonts/Supplemental/Arial Italic.ttf",
            "/System/Library/Fonts/Supplemental/Arial Bold Italic.ttf",
        ),
    ]

    for regular_path, bold_path, italic_path, bold_italic_path in font_families:
        if not os.path.isfile(regular_path):
            continue
        try:
            pdfmetrics.registerFont(TTFont("SongNhatUnicode", regular_path))
            effective_bold = bold_path if os.path.isfile(bold_path) else regular_path
            effective_italic = italic_path if os.path.isfile(italic_path) else regular_path
            effective_bold_italic = (
                bold_italic_path if os.path.isfile(bold_italic_path) else effective_bold
            )
            pdfmetrics.registerFont(TTFont("SongNhatUnicode-Bold", effective_bold))
            pdfmetrics.registerFont(TTFont("SongNhatUnicode-Italic", effective_italic))
            pdfmetrics.registerFont(TTFont("SongNhatUnicode-BoldItalic", effective_bold_italic))
            pdfmetrics.registerFontFamily(
                "SongNhatUnicode",
                normal="SongNhatUnicode",
                bold="SongNhatUnicode-Bold",
                italic="SongNhatUnicode-Italic",
                boldItalic="SongNhatUnicode-BoldItalic",
            )
            return "SongNhatUnicode", "SongNhatUnicode-Bold"
        except Exception:
            continue

    logger.warning("No Unicode TrueType font found; falling back to Helvetica for PDF export")
    return "Helvetica", "Helvetica-Bold"


def _build_customer_pdf(ticket: Any, package: Any, engineer_name: str) -> bytes:
    try:
        from reportlab.lib import colors
        from reportlab.lib.enums import TA_LEFT
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import mm
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
    except ImportError as exc:  # pragma: no cover - dependency guard
        raise HTTPException(status_code=503, detail="PDF export dependency is not installed") from exc

    font_name, bold_font_name = _register_unicode_pdf_fonts()
    ticket_number = _public_text(getattr(ticket, "ticket_number", "")) or str(ticket.id)
    safe_meta_ticket = re.sub(r"[^A-Za-z0-9_.-]", "_", ticket_number) or "Support"

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=20 * mm,
        leftMargin=20 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
        title=f"SongNhat Support Response - {safe_meta_ticket}",
        author="SongNhat Technical Support",
        subject="Official Technical Support Response",
        creator="SongNhat Support System",
        keywords="SongNhat, Technical Support, Approved Response",
    )
    styles = getSampleStyleSheet()
    styles.add(
        ParagraphStyle(
            name="SNBody",
            parent=styles["BodyText"],
            fontName=font_name,
            fontSize=9,
            leading=14,
            alignment=TA_LEFT,
            spaceAfter=5,
        )
    )
    styles.add(
        ParagraphStyle(
            name="SNTitle",
            parent=styles["Title"],
            fontName=bold_font_name,
            fontSize=17,
            leading=22,
            textColor=colors.HexColor("#17365D"),
        )
    )
    styles.add(
        ParagraphStyle(
            name="SNHeading",
            parent=styles["Heading2"],
            fontName=bold_font_name,
            fontSize=11,
            leading=15,
            textColor=colors.HexColor("#17365D"),
            spaceBefore=9,
        )
    )
    story = [
        Paragraph("SONGNHAT", styles["SNTitle"]),
        Paragraph("PHẢN HỒI HỖ TRỢ KỸ THUẬT CHÍNH THỨC", styles["SNHeading"]),
        Spacer(1, 5 * mm),
    ]
    story.append(Paragraph(f"<b>Mã Ticket:</b> {escape(ticket_number)}", styles["SNBody"]))
    story.append(Paragraph("<b>Tiêu đề:</b> " + escape(_public_text(ticket.subject)), styles["SNBody"]))
    story.append(Paragraph("<b>Nội dung hướng dẫn kỹ thuật</b>", styles["SNHeading"]))
    response_text = _public_text(package.draft_response or package.draft)
    if not response_text:
        raise HTTPException(status_code=409, detail="Approved customer response is empty")
    for paragraph in response_text.splitlines() or [response_text]:
        if paragraph.strip():
            story.append(Paragraph(escape(paragraph), styles["SNBody"]))

    story.append(Paragraph("Trích dẫn chứng cứ công khai", styles["SNHeading"]))
    citations = package.citations if isinstance(package.citations, list) else []
    ticket_query = " ".join(
        part.strip()
        for part in (getattr(ticket, "subject", None) or "", getattr(ticket, "description", None) or "")
        if isinstance(part, str) and part.strip()
    )
    if citations and ticket_query:
        from app.schemas.copilot import CitationItem
        from app.services.retriever import extract_fault_and_topic_signals, filter_relevant_citations

        signals = extract_fault_and_topic_signals(ticket_query)
        if signals["fault_codes"] or signals["fault_symptoms"]:
            kept_citations = []
            for raw_cit in citations:
                if isinstance(raw_cit, CitationItem):
                    cit_obj = raw_cit
                elif isinstance(raw_cit, dict):
                    cit_obj = CitationItem(
                        document_title=str(raw_cit.get("document_title") or raw_cit.get("document_name") or raw_cit.get("document") or ""),
                        page_number=int(raw_cit.get("page_number") or raw_cit.get("page") or 1),
                        content_snippet=str(raw_cit.get("content_snippet") or raw_cit.get("passage_content") or raw_cit.get("evidence") or ""),
                        section=raw_cit.get("section") or raw_cit.get("section_name") or raw_cit.get("section_number"),
                        document_code=raw_cit.get("document_code"),
                        passage_id=raw_cit.get("passage_id") or raw_cit.get("id"),
                    )
                else:
                    kept_citations.append(raw_cit)
                    continue
                if filter_relevant_citations(ticket_query, [cit_obj]):
                    kept_citations.append(raw_cit)
            citations = kept_citations
    safe_citations = [_citation_public_fields(item) for item in citations]
    safe_citations = [item for item in safe_citations if item]
    if safe_citations:
        for index, item in enumerate(safe_citations, 1):
            bits = []
            for label in ("document", "document_code", "section", "page", "version", "status", "evidence", "url"):
                if item.get(label):
                    bits.append(f"{label}: {item[label]}")
            story.append(Paragraph(escape(f"{index}. " + " | ".join(bits)), styles["SNBody"]))
    else:
        story.append(Paragraph("Không có trích dẫn chứng cứ công khai được lưu cho phản hồi này.", styles["SNBody"]))

    story.append(Spacer(1, 4 * mm))
    story.append(Paragraph("<b>Kỹ sư phê duyệt:</b> " + escape(_public_text(engineer_name)), styles["SNBody"]))
    story.append(
        Paragraph("Tài liệu được tạo tự động từ phản hồi đã được phê duyệt trên hệ thống SongNhat.", styles["SNBody"])
    )
    doc.build(story)
    return buffer.getvalue()


def _extract_package_source_ids_and_validate_statuses(package: Any) -> tuple[list[str], list[str]]:
    """Extract cited knowledge source identifiers and reject forbidden citation statuses.

    Returns `(cited_source_ids, superseded_sources)` so forbidden statuses (`withdrawn`, `revoked`,
    `draft`, `unapproved`, `restricted`) block 403 immediately while `superseded` feeds REV 07 drift.
    """
    cited_source_ids: list[str] = []
    superseded_sources: list[str] = []
    raw_citations = getattr(package, "citations", None)
    if not isinstance(raw_citations, list):
        return cited_source_ids, superseded_sources

    forbidden_statuses = set(ticket_repository.FORBIDDEN_SOURCE_STATUSES)
    for cit in raw_citations:
        if not isinstance(cit, dict):
            continue
        cit_status = str(cit.get("status") or "current").strip().lower()
        if cit_status in forbidden_statuses:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Knowledge source status '{cit_status}' is not permitted for export",
            )
        if cit_status in ticket_repository.SUPERSEDED_SOURCE_STATUSES:
            label = str(cit.get("document_code") or cit.get("passage_id") or cit.get("document_name") or "unknown")
            superseded_sources.append(f"'{label}' (status='superseded')")
        for key in ("passage_id", "source_id", "id", "document_code"):
            val = cit.get(key)
            if val is not None and str(val).strip():
                val_str = str(val).strip()
                if val_str not in cited_source_ids:
                    cited_source_ids.append(val_str)
    return cited_source_ids, superseded_sources


@approval_router.get("/{ticket_id}/outcome")
async def get_copilot_outcome(
    ticket_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_viewer_role),
) -> dict[str, Any]:
    """Return separated 9-state outcome lifecycle status & evidence for `ticket_id` (REV 05)."""
    from models import Ticket

    parsed_id = _to_uuid(ticket_id)
    ticket = (await db.execute(select(Ticket).where(Ticket.id == parsed_id))).scalars().first()
    pkg = await ticket_repository.get_latest_package_for_ticket(db, parsed_id)
    if pkg is None:
        cached = _APPROVAL_CACHE.get(str(ticket_id))
        if cached is not None:
            return {
                "ticket_id": str(ticket_id),
                "ticket_status": getattr(ticket, "status", None),
                "outcome_status": ticket_repository.normalize_outcome_status(cached.get("outcome_status")),
                "outcome_evidence": dict(cached.get("outcome_evidence") or {}),
            }
        raise HTTPException(status_code=404, detail=f"No Copilot package found for ticket '{ticket_id}'")
    return {
        "ticket_id": str(ticket_id),
        "ticket_status": getattr(ticket, "status", None),
        "outcome_status": ticket_repository.normalize_outcome_status(pkg.outcome_status),
        "outcome_evidence": dict(pkg.outcome_evidence or {}),
        "approval_status": _normalize_approval_status(pkg.approval_status),
    }


@approval_router.patch("/{ticket_id}/outcome")
async def update_copilot_outcome(
    ticket_id: str,
    payload: OutcomeUpdateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_viewer_role),
) -> dict[str, Any]:
    """Update the 9-state separated outcome lifecycle without conflating Ticket.status (REV 04 / REV 05)."""
    from models import Ticket

    parsed_id = _to_uuid(ticket_id)
    ticket = (await db.execute(select(Ticket).where(Ticket.id == parsed_id))).scalars().first()
    pkg = await ticket_repository.get_latest_package_for_ticket(db, parsed_id)
    if ticket is None or pkg is None:
        raise HTTPException(status_code=404, detail="Ticket or Copilot package not found")

    current_outcome = ticket_repository.normalize_outcome_status(pkg.outcome_status)
    target_outcome = payload.outcome_status.value

    # REV 05: Administrative closure must NEVER silently or directly become customer_confirmed_resolved.
    if (
        current_outcome == OutcomeStatusEnum.ADMINISTRATIVELY_CLOSED.value
        and target_outcome == OutcomeStatusEnum.CUSTOMER_CONFIRMED_RESOLVED.value
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Đóng hành chính (administratively_closed) không được chuyển trực tiếp thành "
                "customer_confirmed_resolved khi chưa mở lại (reopened) (REV 05)."
            ),
        )

    effective_actor = payload.actor or current_user.get("email") or "unknown"
    effective_ts = payload.timestamp or datetime.now(timezone.utc).isoformat()
    updated_evidence = ticket_repository.build_outcome_transition_evidence(
        pkg.outcome_evidence,
        new_status=target_outcome,
        actor=effective_actor,
        timestamp=effective_ts,
        evidence_source=payload.evidence_source,
        note=payload.note,
    )

    pkg.outcome_status = target_outcome
    pkg.outcome_evidence = updated_evidence
    pkg.updated_at = datetime.now(timezone.utc)
    await db.commit()

    key = str(ticket_id)
    if key in _APPROVAL_CACHE:
        _APPROVAL_CACHE[key]["outcome_status"] = target_outcome
        _APPROVAL_CACHE[key]["outcome_evidence"] = updated_evidence

    return {
        "ticket_id": str(ticket.id),
        "ticket_number": ticket.ticket_number,
        "ticket_status": ticket.status,
        "outcome_status": pkg.outcome_status,
        "outcome_evidence": pkg.outcome_evidence,
        "approval_status": _normalize_approval_status(pkg.approval_status),
    }


@approval_router.get("/{ticket_id}/export")
async def export_approved_response(
    ticket_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(_export_user),
    intended_recipient: Optional[str] = None,
) -> StreamingResponse:
    """Export the approved customer-facing response as a sanitized PDF (CRM-59 / CRM-60 / CRM-77 / CRM-92)."""
    from models import CopilotPackage, KnowledgePassage, Ticket

    if not isinstance(intended_recipient, str):
        intended_recipient = None

    if not revocation_repository.is_authoritative_check_available():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authoritative authorization service unavailable; failing closed",
        )

    try:
        parsed_id = uuid.UUID(ticket_id)
    except ValueError:
        parsed_id = _to_uuid(ticket_id)

    ticket = (await db.execute(select(Ticket).where(Ticket.id == parsed_id))).scalars().first()
    package = (
        await db.execute(
            select(CopilotPackage)
            .where(CopilotPackage.ticket_id == parsed_id)
            .order_by(CopilotPackage.updated_at.desc(), CopilotPackage.created_at.desc())
        )
    ).scalars().first()
    if ticket is None or package is None:
        raise HTTPException(status_code=404, detail="Ticket or Copilot response not found")

    cited_source_ids, superseded_from_citations = _extract_package_source_ids_and_validate_statuses(package)
    locked_source_versions = getattr(package, "source_versions", None)
    if not isinstance(locked_source_versions, dict):
        locked_source_versions = {}

    live_source_check: dict[str, Any] = {
        "forbidden_403": None,
        "drifted_sources": [],
        "extra_source_ids": [],
    }
    if isinstance(db, AsyncSession) and (cited_source_ids or locked_source_versions):
        live_source_check = await ticket_repository.inspect_live_source_integrity(
            db,
            getattr(package, "citations", None),
            locked_source_versions,
        )
        for extra_id in live_source_check["extra_source_ids"]:
            if extra_id not in cited_source_ids:
                cited_source_ids.append(extra_id)

    normalized_caller = _normalize_user_for_legacy_guard(current_user)
    candidate_case_ids = [
        cid
        for cid in dict.fromkeys(
            [
                str(ticket_id),
                str(getattr(ticket, "id", "") or ""),
                str(getattr(ticket, "ticket_number", "") or ""),
            ]
        )
        if cid
    ]
    try:
        revoked_case_id = next(
            (cid for cid in candidate_case_ids if revocation_repository.is_case_revoked(cid)),
            None,
        )
    except revocation_repository.RevocationStoreUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    allowed_cases = normalized_caller.get("allowed_cases")
    if revoked_case_id is not None:
        effective_case_id = revoked_case_id
    elif allowed_cases is not None:
        effective_case_id = next(
            (cid for cid in candidate_case_ids if cid in allowed_cases),
            candidate_case_ids[0],
        )
    else:
        effective_case_id = str(getattr(ticket, "ticket_number", None) or getattr(ticket, "id", None) or ticket_id)

    effective_account_id = getattr(ticket, "account_id", None) or getattr(ticket, "account_key", None)

    # CRM-114 / OPS 05 / SEC 04: Run user/case/source revocation & scope checks BEFORE pending-approval check
    # so revoked user/case/source consistently returns 403 Forbidden whether package is PENDING or APPROVED.
    try:
        auth_service.verify_export_access(
            normalized_caller,
            case_id=effective_case_id,
            account_id=effective_account_id,
            source_ids=cited_source_ids,
            requires_technical_approval=False,
        )
    except (
        auth_service.PolicyServiceUnavailableError,
        revocation_repository.RevocationStoreUnavailableError,
    ) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except (auth_service.AccessRevokedError, auth_service.InsufficientScopeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc

    if live_source_check["forbidden_403"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(live_source_check["forbidden_403"]),
        )

    # CRM-147 / DEMO-05 / SUP 04 / REV 07: Strictly block PDF export whenever ticket is hazard-escalated.
    if bool(getattr(ticket, "is_hazard_escalated", False)):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "SUP 04 / DEMO-05 / REV 07: Ticket đang ở trạng thái chuyển cấp an toàn khẩn cấp "
                "(is_hazard_escalated=True) — nghiêm cấm xuất PDF phản hồi khách hàng."
            ),
        )

    if str(package.approval_status).upper() != "APPROVED":
        raise HTTPException(status_code=409, detail="Only approved responses can be exported")
    if not package.reviewed_by:
        raise HTTPException(status_code=409, detail="Approval reviewer is missing")

    reviewer = user_repository.get_user_by_email(package.reviewed_by)
    raw_reviewer_role = (reviewer or {}).get("role", "")
    normalized_reviewer_role = (
        _CRM40_ROLE_TO_LEGACY.get(str(raw_reviewer_role).strip().upper(), str(raw_reviewer_role).strip().lower())
        if raw_reviewer_role
        else None
    )

    try:
        auth_service.verify_export_access(
            normalized_caller,
            case_id=effective_case_id,
            account_id=effective_account_id,
            source_ids=cited_source_ids,
            approved_by_role=normalized_reviewer_role,
            requires_technical_approval=True,
        )
    except (
        auth_service.PolicyServiceUnavailableError,
        revocation_repository.RevocationStoreUnavailableError,
    ) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except (auth_service.AccessRevokedError, auth_service.InsufficientScopeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc

    # CRM-114 / REV 07: Live source version/revision/superseded drift check; persist invalidation_reason.
    drifted_sources = list(
        dict.fromkeys([*superseded_from_citations, *live_source_check["drifted_sources"]])
    )
    if drifted_sources:
        if isinstance(db, AsyncSession) and hasattr(package, "invalidation_reason"):
            package.invalidation_reason = "SOURCE_VERSION_CHANGED"
            package.updated_at = datetime.now(timezone.utc)
            await db.commit()
        cache_key = str(ticket_id)
        if cache_key in _APPROVAL_CACHE:
            _APPROVAL_CACHE[cache_key]["invalidation_reason"] = "SOURCE_VERSION_CHANGED"
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "SOURCE_VERSION_CHANGED: Nguồn trích dẫn đã thay đổi phiên bản hoặc bị thay thế "
                f"({'; '.join(drifted_sources)}) — cần phê duyệt lại (REV 02/07)."
            ),
        )

    # CRM-92 / REV 07: Explicit invalidation reason check (new reply, changed recipient/device).
    stored_invalidation = getattr(package, "invalidation_reason", None)
    if stored_invalidation:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(stored_invalidation))

    # CRM-92 / REV 02: Live 1-business-day expiration enforcement.
    expired, exp_dt = ticket_repository.is_approval_expired(
        getattr(package, "approval_expires_at", None),
        getattr(package, "reviewed_at", None),
    )
    if expired:
        exp_label = exp_dt.isoformat() if exp_dt else "unknown"
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Phê duyệt đã hết hạn sau 1 ngày làm việc (hết hạn lúc {exp_label}) — "
                "vui lòng phê duyệt lại trước khi xuất PDF (REV 02)."
            ),
        )

    # CRM-92 / REV 02 & REV 07: Live intended_recipient binding verification.
    locked_recipient = getattr(package, "intended_recipient", None)
    if locked_recipient:
        if intended_recipient is not None and intended_recipient.strip() != locked_recipient:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Người nhận yêu cầu xuất ('{intended_recipient.strip()}') không khớp với "
                    f"người nhận đã phê duyệt ('{locked_recipient}') (REV 02)."
                ),
            )
        live_ticket_recipient = ticket_repository.resolve_ticket_recipient(ticket)
        if live_ticket_recipient and live_ticket_recipient != locked_recipient:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Người nhận trên ticket đã thay đổi ('{live_ticket_recipient}' != '{locked_recipient}') — "
                    "phê duyệt hiện tại đã mất hiệu lực, vui lòng phê duyệt lại (REV 02/07)."
                ),
            )

    # CRM-105 / OPS 07 / SUP 07: Re-check unresolved placeholders immediately before PDF export
    # (catches drafts tampered directly in DB after approval; blocks 409 without generating PDF).
    raw_export_draft = getattr(package, "draft_response", None) or getattr(package, "draft", None) or ""
    enforce_no_unresolved_placeholders(raw_export_draft, stage="export")

    # CRM-92 / REV 02 & OPS 07: Live exact customer text SHA-256 hash verification.
    locked_hash = getattr(package, "approved_text_hash", None)
    if locked_hash:
        live_customer_text = _public_text(raw_export_draft)
        live_hash = ticket_repository.compute_text_sha256(live_customer_text)
        if live_hash != locked_hash:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "Nội dung phản hồi gửi khách đã thay đổi so với bản được phê duyệt "
                    "(approved_text_hash mismatch - REV 02/03)."
                ),
            )

    # CRM-92 / REV 02 & REV 03: Live policy_version verification.
    locked_policy = getattr(package, "policy_version", None)
    if locked_policy:
        live_policy = ticket_repository.get_current_policy_version()
        if locked_policy != live_policy:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Phiên bản chính sách đã thay đổi ('{locked_policy}' -> '{live_policy}') — "
                    "cần phê duyệt lại trước khi xuất PDF (REV 02/03)."
                ),
            )

    engineer_name = (reviewer or {}).get("full_name") or "Kỹ sư phê duyệt"
    pdf_bytes = _build_customer_pdf(ticket, package, engineer_name)

    # CRM-92 / REV 05: Exporting advances outcome_status to 'exported' (never 'customer_confirmed_resolved').
    if isinstance(db, AsyncSession) and hasattr(package, "outcome_status"):
        cur_outcome = ticket_repository.normalize_outcome_status(getattr(package, "outcome_status", None))
        if cur_outcome in {OutcomeStatusEnum.DRAFT.value, OutcomeStatusEnum.APPROVED.value}:
            now_dt = datetime.now(timezone.utc)
            package.outcome_status = OutcomeStatusEnum.EXPORTED.value
            package.outcome_evidence = ticket_repository.build_outcome_transition_evidence(
                getattr(package, "outcome_evidence", None),
                new_status=OutcomeStatusEnum.EXPORTED.value,
                actor=current_user.get("email") or "system",
                timestamp=now_dt.isoformat(),
            )
            package.updated_at = now_dt
            await db.commit()

    filename = f"SongNhat_Response_{_public_text(ticket.ticket_number or str(ticket.id))}.pdf"
    safe_filename = re.sub(r"[^A-Za-z0-9_.-]", "_", filename)
    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{safe_filename}"', "Cache-Control": "no-store"},
    )


# If `camunda_workflow` was imported before `app.main`, `register_backend_components()` ran
# before routes were attached to `router` / `approval_router`; mount them now.
import app.main as _app_main  # noqa: E402

if _app_main._backend_components_registered and not any(
    getattr(r, "router", None) is approval_router
    or getattr(r, "path", "") == "/api/v1/copilot/{ticket_id}/approve"
    for r in _app_main.app.routes
):
    _app_main.app.include_router(router, dependencies=[Depends(_app_main._copilot_role_guard)])
    _app_main.app.include_router(approval_router)
