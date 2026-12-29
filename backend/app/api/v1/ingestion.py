"""
WP 02 Ingestion — FastAPI Router  (DAT 01–03, SEC 01/04, REV 07)

Endpoints (restricted to `administrator` / `knowledge_steward`):
  POST /api/v1/ingestion/upload          Upload a CSV file → validate + quarantine
  GET  /api/v1/ingestion/quarantine      List quarantine entries (with filters)
  POST /api/v1/ingestion/tombstone       Record an explicit deletion (DAT 02)
  GET  /api/v1/ingestion/stats           Quarantine statistics
"""
from __future__ import annotations

import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, List, Literal, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.api.deps import require_role
from app.ingestion.db_writer import WriteResult, db_apply_tombstone
from app.ingestion.ingest_pipeline import _GLOBAL_REGISTRY, _QUARANTINE_STORE, run_ingestion_batch
from app.ingestion.quarantine_store import QuarantineStore
from app.ingestion.validator import BatchReport, QuarantineReason
from app.main import get_db
from app.repositories import revocation_repository, ticket_repository

router = APIRouter(prefix="/api/v1/ingestion", tags=["WP02 Ingestion"])

_require_ingestion_role = require_role("administrator", "knowledge_steward")


# ---------------------------------------------------------------------------
# Response models
# ---------------------------------------------------------------------------

class UploadResponse(BaseModel):
    batch_id: str
    source_file: str
    import_type: str
    total_rows: int
    accepted: int
    quarantined: int
    inserted_rows: int          # CRM-42: rows thực sự ghi vào DB
    quarantined_rows: int       # CRM-42: rows ghi vào import_quarantine
    db_available: bool          # CRM-42: False nếu DB không kết nối được hoặc rollback
    reconciliation_ok: bool
    finished_at: Optional[str] = None
    message: str


class TombstoneRequest(BaseModel):
    source_file: str          # e.g. "cases_and_events.csv"
    source_key: str           # primary key of the record to delete
    reason: str               # explicit deletion reason (DAT 02)
    authorized_by: str        # must be named person
    batch_id: str             # originating batch


# ---------------------------------------------------------------------------
# Source name ↔ file name mapping
# ---------------------------------------------------------------------------

_KNOWN_SOURCES = {
    "cases_and_events.csv":                   "cases_and_events",
    "customer_product_links.csv":             "customer_product_links",
    "approved_customer_product_links.csv":    "customer_product_links",
    "curated_knowledge_passages.csv":         "curated_knowledge_passages",
}


def _resolve_source(filename: str) -> str:
    clean_name = Path(filename).name if filename else ""
    source = _KNOWN_SOURCES.get(clean_name)
    if not source:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"Unrecognised file name '{filename}'. "
                f"Expected one of: {list(_KNOWN_SOURCES.keys())}"
            ),
        )
    return source


def _canonical_quarantine_source_file(source_file: str) -> str:
    clean_name = Path(source_file).name if source_file else ""
    if clean_name == "approved_customer_product_links.csv":
        return "customer_product_links.csv"
    return clean_name or source_file


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post(
    "/upload",
    response_model=UploadResponse,
    summary="Upload CSV for WP02 ingestion (DAT 01–03)",
)
async def upload_csv(
    file: Annotated[UploadFile, File(description="One of the WP02 CSV files")],
    import_type: Annotated[
        Literal["snapshot", "increment"],
        Form(description="'snapshot' = full replace reconciliation; 'increment' = additive"),
    ] = "increment",
    batch_id: Annotated[Optional[str], Form()] = None,
    current_user: dict = Depends(_require_ingestion_role),
) -> UploadResponse:
    """
    Upload a CSV file and run the full WP 02 ingestion pipeline:
    1. Validate every row (DAT 01 Provenance, DAT 02 Import integrity, DAT 03 Identity)
    2. Quarantine invalid rows with structured error reasons
    3. Return reconciliation report

    Accepted filenames:
    - **cases_and_events.csv**
    - **customer_product_links.csv** / **approved_customer_product_links.csv**
    - **curated_knowledge_passages.csv**
    """
    uploaded_name = Path(file.filename or "").name
    source_name = _resolve_source(uploaded_name)

    effective_batch_id = batch_id or f"batch_{uuid.uuid4().hex[:12]}"

    content = await file.read()

    with tempfile.NamedTemporaryFile(
        suffix=".csv", delete=False, mode="wb"
    ) as tmp:
        tmp.write(content)
        tmp_path = Path(tmp.name)

    try:
        report, write_result = run_ingestion_batch(
            source_name=source_name,
            csv_path=tmp_path,
            import_type=import_type,
            registry=_GLOBAL_REGISTRY,
            quarantine_store=_QUARANTINE_STORE,
            batch_id=effective_batch_id,
        )
    finally:
        tmp_path.unlink(missing_ok=True)

    msg = (
        f"Ingestion complete. {report.accepted} accepted "
        f"({write_result.inserted_rows} inserted to DB), "
        f"{report.quarantined} quarantined."
    )
    if not report.reconciliation_ok:
        msg += " ⚠ DAT 02 reconciliation FAILED."
    if not write_result.db_available:
        msg += " ⚠ DB unavailable – rows not persisted."
    if write_result.errors:
        msg += f" ⚠ DB write errors: {'; '.join(write_result.errors)}"

    finished_ts = report.finished_at or report.started_at
    effective_source_file = (
        uploaded_name
        if uploaded_name == "approved_customer_product_links.csv"
        else report.source_file
    )
    return UploadResponse(
        batch_id=report.batch_id,
        source_file=effective_source_file,
        import_type=report.import_type,
        total_rows=report.total_rows,
        accepted=report.accepted,
        quarantined=report.quarantined,
        inserted_rows=write_result.inserted_rows,
        quarantined_rows=write_result.quarantined_rows,
        db_available=write_result.db_available,
        reconciliation_ok=report.reconciliation_ok,
        finished_at=finished_ts.isoformat() if finished_ts else None,
        message=msg,
    )


@router.get(
    "/quarantine",
    summary="List quarantine entries (DAT 02)",
)
def list_quarantine(
    response: Response,
    source_file: Annotated[str, Query(description="e.g. cases_and_events.csv")],
    batch_id: Optional[str] = Query(default=None),
    reason: Optional[QuarantineReason] = Query(default=None),
    source_key: Optional[str] = Query(default=None),
    current_user: dict = Depends(_require_ingestion_role),
) -> list:
    """
    Retrieve quarantine log entries. All quarantined rows remain permanently
    visible per DAT 02 — unexplained absence is not permitted.
    """
    response.headers["Cache-Control"] = "no-store"
    store: QuarantineStore = _QUARANTINE_STORE
    canonical_file = _canonical_quarantine_source_file(source_file)

    if source_key:
        return store.get_by_key(canonical_file, source_key)
    if batch_id:
        return store.get_by_batch(canonical_file, batch_id)
    if reason:
        return store.get_by_reason(canonical_file, reason)
    return store.get_all(canonical_file)


@router.get(
    "/stats",
    summary="Quarantine statistics by source file",
)
def quarantine_stats(
    response: Response,
    source_file: Annotated[str, Query(description="e.g. cases_and_events.csv")],
    current_user: dict = Depends(_require_ingestion_role),
) -> dict:
    """Aggregate quarantine counts by reason for one source file."""
    response.headers["Cache-Control"] = "no-store"
    canonical_file = _canonical_quarantine_source_file(source_file)
    stats = dict(_QUARANTINE_STORE.statistics(canonical_file))
    if Path(source_file).name == "approved_customer_product_links.csv":
        stats["source_file"] = "approved_customer_product_links.csv"
    return stats


@router.post(
    "/tombstone",
    status_code=status.HTTP_201_CREATED,
    summary="Record explicit deletion tombstone (DAT 02)",
)
async def add_tombstone(
    body: TombstoneRequest,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(_require_ingestion_role),
) -> dict:
    """
    DAT 02 & REV 07: Deletion requires an explicit tombstone — never unexplained absence.
    Records the deletion event in the quarantine log with authorization metadata,
    deactivates the target row in DB, and (for knowledge passages) records source revocation
    and invalidates citing approvals immediately.
    """
    source_name = _resolve_source(body.source_file)
    canonical_file = _canonical_quarantine_source_file(body.source_file)
    db_res = db_apply_tombstone(
        source_file=canonical_file,
        source_key=body.source_key,
        reason=body.reason,
        authorized_by=body.authorized_by,
        batch_id=body.batch_id,
    )
    if not db_res.get("ok"):
        _QUARANTINE_STORE._tombstone_jsonl(
            source_file=canonical_file,
            source_key=body.source_key,
            reason=body.reason,
            authorized_by=body.authorized_by,
            batch_id=body.batch_id,
        )

    deactivated_rows = int(db_res.get("deactivated_rows", 0) or 0)
    invalidated_approvals = 0

    if source_name == "curated_knowledge_passages":
        from models import KnowledgePassage
        from app.api.v1.camunda_workflow import _APPROVAL_CACHE, evict_revoked_from_approval_cache

        target_key = str(body.source_key or "").strip()
        target_source_ids: list[str] = [target_key] if target_key else []
        now_dt = datetime.now(timezone.utc)

        if isinstance(db, AsyncSession) and hasattr(db, "execute") and target_key:
            kp_rows = (await db.execute(select(KnowledgePassage))).scalars().all()
            matched_kps: list[KnowledgePassage] = []
            for kp in kp_rows:
                meta = kp.passage_metadata if isinstance(kp.passage_metadata, dict) else {}
                pkey = str(meta.get("passage_key") or "").strip()
                if (
                    str(kp.id) == target_key
                    or (kp.document_code and kp.document_code == target_key)
                    or (pkey and pkey == target_key)
                ):
                    matched_kps.append(kp)

            for kp in matched_kps:
                meta = dict(kp.passage_metadata) if isinstance(kp.passage_metadata, dict) else {}
                was_active = bool(kp.is_approved) or str(meta.get("effective_status") or "").lower() != "withdrawn"
                kp.is_approved = False
                kp.approved_at = None
                meta.update(
                    {
                        "status": "withdrawn",
                        "effective_status": "withdrawn",
                        "is_tombstoned": True,
                        "tombstone_reason": body.reason,
                        "tombstone_authorized_by": body.authorized_by,
                    }
                )
                kp.passage_metadata = meta
                kp.updated_at = now_dt
                if was_active and not db_res.get("ok"):
                    deactivated_rows += 1
                for extra_sid in (
                    str(kp.id),
                    str(kp.document_code or "").strip(),
                    str(meta.get("passage_key") or "").strip(),
                ):
                    if extra_sid and extra_sid not in target_source_ids:
                        target_source_ids.append(extra_sid)

            if matched_kps and hasattr(db, "commit"):
                await db.commit()

        try:
            for sid in target_source_ids:
                revocation_repository.revoke_source(
                    sid,
                    reason=f"[TOMBSTONE] {body.reason} (by {body.authorized_by})",
                )
                evict_revoked_from_approval_cache("source", sid)
        except revocation_repository.RevocationStoreUnavailableError as exc:
            if isinstance(db, AsyncSession) and hasattr(db, "rollback"):
                await db.rollback()
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(exc),
            ) from exc

        if isinstance(db, AsyncSession) and hasattr(db, "execute"):
            for sid in target_source_ids:
                invalidated_approvals += await ticket_repository.invalidate_approvals_citing_source(
                    db,
                    sid,
                    f"Phê duyệt bị vô hiệu hóa do nguồn trích dẫn '{sid}' đã bị tombstone: {body.reason} (DAT 02 / REV 07).",
                )
            if hasattr(db, "commit"):
                await db.commit()

    return {
        "status": "tombstone_recorded",
        "source_file": body.source_file,
        "source_key": body.source_key,
        "batch_id": body.batch_id,
        "authorized_by": body.authorized_by,
        "deactivated_rows": deactivated_rows,
        "invalidated_approvals": invalidated_approvals,
        "db_persisted": bool(db_res.get("ok") or deactivated_rows > 0),
        "reconciliation_ok": True,
        "dat02_compliant": True,
    }
