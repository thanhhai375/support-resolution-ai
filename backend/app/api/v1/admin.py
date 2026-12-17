"""Admin endpoints for SongNhat RFP OPS 08 Exit Export and CRM-71/CRM-78 Dashboard KPIs."""
from __future__ import annotations

import io
import json
import zipfile
from datetime import datetime, timezone
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.main import get_db
from app.services.copilot_engine import DEFAULT_MODEL_VERSION, DEFAULT_PROMPT_VERSION
from models import AuditLog, CopilotPackage, KnowledgePassage, Ticket

router = APIRouter(prefix="/api/v1/admin", tags=["Admin"])


def _require_admin(current_user: dict = Depends(get_current_user)) -> dict:
    """Strictly restrict access to ADMIN / administrator role (403 otherwise)."""
    role = str(current_user.get("role") or "").strip().lower()
    if role not in {"admin", "administrator"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Forbidden: ADMIN role required",
        )
    return current_user


def _iso(val: Any) -> str | None:
    if val is None:
        return None
    if hasattr(val, "isoformat"):
        return val.isoformat()
    return str(val)


def _serialize_case(ticket: Ticket) -> Dict[str, Any]:
    return {
        "id": str(ticket.id),
        "ticket_number": ticket.ticket_number,
        "product_id": str(ticket.product_id) if ticket.product_id else None,
        "category_id": str(ticket.category_id) if ticket.category_id else None,
        "subject": ticket.subject,
        "description": ticket.description,
        "serial_number": ticket.serial_number,
        "firmware_version": ticket.firmware_version,
        "is_hazard_escalated": bool(ticket.is_hazard_escalated),
        "hazard_reason": ticket.hazard_reason,
        "status": ticket.status,
        "priority": ticket.priority,
        "created_by": ticket.created_by,
        "assigned_to": ticket.assigned_to,
        "created_at": _iso(ticket.created_at),
        "updated_at": _iso(ticket.updated_at),
    }


def _serialize_knowledge_reference(passage: KnowledgePassage) -> Dict[str, Any]:
    meta = passage.passage_metadata if isinstance(passage.passage_metadata, dict) else {}
    return {
        "id": str(passage.id),
        "product_id": str(passage.product_id) if passage.product_id else None,
        "document_name": passage.document_name,
        "document_code": passage.document_code,
        "section_name": passage.section_name,
        "section_number": passage.section_number,
        "page_number": passage.page_number,
        "passage_content": passage.passage_content,
        "is_approved": bool(passage.is_approved),
        "approved_at": _iso(passage.approved_at),
        "approved_by": passage.approved_by,
        "revision": meta.get("revision") or meta.get("version") or passage.version,
        "status": meta.get("status") or ("current" if passage.is_approved else "draft"),
        "metadata": meta,
        "created_at": _iso(passage.created_at),
        "updated_at": _iso(passage.updated_at),
    }


def _serialize_mapping(pkg: CopilotPackage, ticket_map: Dict[Any, Ticket]) -> Dict[str, Any]:
    ticket = ticket_map.get(pkg.ticket_id)
    citations = pkg.citations if isinstance(pkg.citations, list) else []
    citation_passage_ids = [
        c.get("passage_id")
        for c in citations
        if isinstance(c, dict) and c.get("passage_id") is not None
    ]
    return {
        "package_id": str(pkg.id),
        "ticket_id": str(pkg.ticket_id),
        "ticket_number": ticket.ticket_number if ticket else None,
        "product_id": str(ticket.product_id) if ticket and ticket.product_id else None,
        "intent": pkg.intent,
        "approval_status": pkg.approval_status,
        "package_status": pkg.package_status,
        "citations": citations,
        "citation_passage_ids": citation_passage_ids,
        "created_at": _iso(pkg.created_at),
    }


def _serialize_audit_entry(log: AuditLog) -> Dict[str, Any]:
    return {
        "source": "audit_logs",
        "id": str(log.id),
        "action": log.action,
        "resource_type": log.resource_type,
        "resource_id": log.resource_id,
        "actor_email": log.actor_email,
        "actor_role": log.actor_role,
        "status_code": log.status_code,
        "details": log.details if isinstance(log.details, dict) else {},
        "created_at": _iso(log.created_at),
    }


def _serialize_package_telemetry_audit(pkg: CopilotPackage) -> Dict[str, Any]:
    return {
        "source": "copilot_packages",
        "package_id": str(pkg.id),
        "ticket_id": str(pkg.ticket_id),
        "approval_status": pkg.approval_status,
        "reviewed_by": pkg.reviewed_by,
        "reviewed_at": _iso(pkg.reviewed_at),
        "review_note": pkg.review_note,
        "model_version": pkg.model_version,
        "prompt_version": pkg.prompt_version,
        "token_usage": pkg.token_usage if isinstance(pkg.token_usage, dict) else {},
        "latency_ms": pkg.latency_ms,
        "grounding_score": pkg.grounding_score,
        "package_status": pkg.package_status,
        "hold_reason": pkg.hold_reason,
        "created_at": _iso(pkg.created_at),
    }


@router.get(
    "/exit-export",
    summary="Exit Export chuẩn SongNhat RFP OPS 08 (ADMIN only)",
)
async def exit_export(
    format: str = Query(default="zip", pattern="^(zip|json)$"),
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(_require_admin),
):
    """Export all 5 open datasets (cases, knowledge_references, mappings, versions, audit_logs)."""
    tickets_res = await db.execute(select(Ticket))
    tickets: List[Ticket] = list(tickets_res.scalars().all())

    passages_res = await db.execute(select(KnowledgePassage))
    passages: List[KnowledgePassage] = list(passages_res.scalars().all())

    packages_res = await db.execute(select(CopilotPackage))
    packages: List[CopilotPackage] = list(packages_res.scalars().all())

    audits_res = await db.execute(select(AuditLog))
    audits: List[AuditLog] = list(audits_res.scalars().all())

    ticket_map = {t.id: t for t in tickets}
    exported_at = datetime.now(timezone.utc).isoformat()

    cases_data = [_serialize_case(t) for t in tickets]
    knowledge_refs_data = [_serialize_knowledge_reference(p) for p in passages]
    mappings_data = [_serialize_mapping(pkg, ticket_map) for pkg in packages]

    knowledge_sources_seen = set()
    knowledge_sources: List[Dict[str, Any]] = []
    for p in passages:
        meta = p.passage_metadata if isinstance(p.passage_metadata, dict) else {}
        rev = str(meta.get("revision") or meta.get("version") or p.version)
        st = str(meta.get("status") or ("current" if p.is_approved else "draft"))
        key = (p.document_code or "", p.document_name, rev, st)
        if key not in knowledge_sources_seen:
            knowledge_sources_seen.add(key)
            knowledge_sources.append(
                {
                    "document_code": p.document_code,
                    "document_name": p.document_name,
                    "revision": rev,
                    "status": st,
                }
            )

    versions_data = {
        "export_schema_version": "1.0.0",
        "rfp_standard": "SongNhat-OPS-08",
        "default_model_version": DEFAULT_MODEL_VERSION,
        "default_prompt_version": DEFAULT_PROMPT_VERSION,
        "package_model_versions": sorted({pkg.model_version for pkg in packages if pkg.model_version}),
        "package_prompt_versions": sorted({pkg.prompt_version for pkg in packages if pkg.prompt_version}),
        "knowledge_sources": knowledge_sources,
    }

    audit_logs_data = [_serialize_audit_entry(a) for a in audits] + [
        _serialize_package_telemetry_audit(pkg) for pkg in packages
    ]

    if format == "json":
        return JSONResponse(
            content={
                "exported_at": exported_at,
                "standard": "SongNhat-OPS-08",
                "cases": cases_data,
                "knowledge_references": knowledge_refs_data,
                "mappings": mappings_data,
                "versions": versions_data,
                "audit_logs": audit_logs_data,
            }
        )

    datasets = {
        "cases.json": cases_data,
        "knowledge_references.json": knowledge_refs_data,
        "mappings.json": mappings_data,
        "versions.json": versions_data,
        "audit_logs.json": audit_logs_data,
    }
    manifest = {
        "exported_at": exported_at,
        "standard": "SongNhat-OPS-08",
        "exported_by": current_user.get("email") or current_user.get("sub") or "admin",
        "files": list(datasets.keys()),
        "counts": {
            "cases": len(cases_data),
            "knowledge_references": len(knowledge_refs_data),
            "mappings": len(mappings_data),
            "audit_logs": len(audit_logs_data),
        },
    }

    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        for filename, payload in datasets.items():
            zf.writestr(filename, json.dumps(payload, ensure_ascii=False, indent=2))
    zip_buffer.seek(0)

    return StreamingResponse(
        zip_buffer,
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="songnhat-exit-export.zip"'},
    )


@router.get(
    "/dashboard/kpis",
    summary="Thống kê KPI Copilot & Ticket (CRM-71 / CRM-78)",
)
async def get_dashboard_kpis(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(_require_admin),
) -> Dict[str, Any]:
    """Compute useful_assistance_rate and escalation_rate directly from copilot_packages and tickets."""
    tickets_res = await db.execute(select(Ticket))
    tickets: List[Ticket] = list(tickets_res.scalars().all())

    packages_res = await db.execute(select(CopilotPackage))
    packages: List[CopilotPackage] = list(packages_res.scalars().all())

    total_tickets = len(tickets)
    total_packages = len(packages)

    escalated_ticket_ids = {
        t.id
        for t in tickets
        if bool(t.is_hazard_escalated)
        or str(t.status or "").strip().upper() in {"ESCALATED", "HAZARD_ESCALATED"}
    }

    useful_packages = 0
    escalated_packages = 0

    for pkg in packages:
        pkg_status = str(pkg.package_status or "COMPLETED").strip().upper()
        approval_status = str(pkg.approval_status or "Pending").strip().upper()
        intent_val = str(pkg.intent or "").strip().upper()

        if pkg_status != "HOLD" and approval_status != "REJECTED":
            useful_packages += 1

        if (
            intent_val == "TECHNICAL_ESCALATION"
            or pkg_status in {"ESCALATED", "HAZARD_ESCALATED"}
            or pkg.ticket_id in escalated_ticket_ids
        ):
            escalated_packages += 1

    useful_assistance_rate = (
        round((useful_packages / total_packages) * 100.0, 2)
        if total_packages > 0
        else 0.0
    )

    if total_packages > 0:
        escalation_rate = round((escalated_packages / total_packages) * 100.0, 2)
    elif total_tickets > 0:
        escalation_rate = round((len(escalated_ticket_ids) / total_tickets) * 100.0, 2)
    else:
        escalation_rate = 0.0

    return {
        "useful_assistance_rate": useful_assistance_rate,
        "escalation_rate": escalation_rate,
        "total_packages": total_packages,
        "useful_packages": useful_packages,
        "escalated_packages": escalated_packages,
        "total_tickets": total_tickets,
    }


# ---------------------------------------------------------------------------
# crm-119 SEC 08: PostgreSQL-backed emergency AI generation kill-switch.
# This section is isolated from the existing export and KPI handlers.
# ---------------------------------------------------------------------------
from sqlalchemy import text as _sql_text
from pydantic import BaseModel as _BaseModel, Field as _Field


_AI_GENERATION_CONTROL_KEY = "ai_generation_enabled"
_MANUAL_AI_FALLBACK = {
    "message": "AI generation is disabled. Continue with manual technical handling.",
    "knowledge_base_path": "/api/knowledge",
    "instruction": "Tra cứu Kho tri thức thủ công, đối chiếu tài liệu gốc và chuyển cấp kỹ sư theo quy trình hiện hành.",
}


async def _ensure_ai_generation_control(db: AsyncSession) -> bool:
    """Create the durable control row on first admin access; never overwrite it."""
    import os
    import app.main as _app_main

    configured_url = os.getenv("DATABASE_URL", "").strip().lower()
    if str(_app_main.DATABASE_URL).startswith("sqlite") and not configured_url.startswith("sqlite"):
        raise RuntimeError(
            "AI control store is using an implicit SQLite fallback; PostgreSQL state cannot be verified"
        )
    await db.execute(_sql_text("""
        CREATE TABLE IF NOT EXISTS system_controls (
            key TEXT PRIMARY KEY,
            value BOOLEAN NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_by VARCHAR(255),
            reason TEXT
        )
    """))
    await db.execute(_sql_text("""
        INSERT INTO system_controls (key, value)
        VALUES (:key, TRUE)
        ON CONFLICT (key) DO NOTHING
    """), {"key": _AI_GENERATION_CONTROL_KEY})
    result = await db.execute(
        _sql_text("SELECT value FROM system_controls WHERE key = :key"),
        {"key": _AI_GENERATION_CONTROL_KEY},
    )
    row = result.first()
    # This initializer is called only by the admin GET/PATCH endpoints.
    # Commit the first-use DDL/default row here; the engine reader is read-only.
    await db.commit()
    return bool(row[0]) if row else False


def _require_manager_or_admin(current_user: dict = Depends(get_current_user)) -> dict:
    role = str(current_user.get("role") or "").strip().lower()
    if role not in {"manager", "knowledge_steward", "admin", "administrator"}:
        raise HTTPException(status_code=403, detail="Forbidden: MANAGER/ADMIN role required")
    return current_user


def _require_admin_for_ai_control(current_user: dict = Depends(get_current_user)) -> dict:
    return _require_admin(current_user)


class AIKillSwitchUpdate(_BaseModel):
    enabled: bool
    reason: str | None = _Field(default=None, max_length=2000)


@router.get("/ai-kill-switch")
async def get_ai_kill_switch(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(_require_manager_or_admin),
):
    """SEC 08: MANAGER/ADMIN may inspect the persisted AI generation control."""
    try:
        enabled = await _ensure_ai_generation_control(db)
    except Exception as exc:
        await db.rollback()
        raise HTTPException(status_code=503, detail="AI control store unavailable; generation is fail-closed") from exc
    return {
        "key": _AI_GENERATION_CONTROL_KEY,
        "enabled": enabled,
        "status": "ENABLED" if enabled else "DISABLED",
        "fallback": None if enabled else _MANUAL_AI_FALLBACK,
    }


@router.patch("/ai-kill-switch")
async def update_ai_kill_switch(
    payload: AIKillSwitchUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(_require_admin_for_ai_control),
):
    """SEC 08: ADMIN-only toggle with a mandatory reason when disabling."""
    reason = (payload.reason or "").strip()
    if not payload.enabled and not reason:
        raise HTTPException(status_code=422, detail="reason is required when disabling AI generation")

    try:
        # Ensure the table/initial row exists, then atomically update control + audit.
        await _ensure_ai_generation_control(db)
        await db.execute(_sql_text("""
            UPDATE system_controls
               SET value = :enabled, updated_at = CURRENT_TIMESTAMP,
                   updated_by = :actor_email, reason = :reason
             WHERE key = :key
        """), {
            "enabled": payload.enabled,
            "actor_email": current_user.get("email") or current_user.get("sub"),
            "reason": reason or None,
            "key": _AI_GENERATION_CONTROL_KEY,
        })
        db.add(AuditLog(
            action="AI_KILL_SWITCH_TOGGLE",
            resource_type="system_control",
            resource_id=_AI_GENERATION_CONTROL_KEY,
            actor_email=current_user.get("email") or current_user.get("sub"),
            actor_role=current_user.get("role"),
            status_code=200,
            details={"enabled": payload.enabled, "reason": reason or None},
        ))
        await db.commit()
        return {
            "key": _AI_GENERATION_CONTROL_KEY,
            "enabled": payload.enabled,
            "status": "ENABLED" if payload.enabled else "DISABLED",
            "reason": reason or None,
            "fallback": None if payload.enabled else _MANUAL_AI_FALLBACK,
        }
    except HTTPException:
        raise
    except Exception as exc:
        await db.rollback()
        raise HTTPException(status_code=503, detail="Could not persist AI kill-switch state or audit event") from exc
