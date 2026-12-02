"""CRM-63 / SEC-04: Deletion Ledger API endpoints.

Chỉ ADMIN và MANAGER mới có quyền tạo và tra cứu deletion ledger.
Các endpoint hiện có (CRM-32, CRM-42) không bị ảnh hưởng.
"""
from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.api.deps import get_current_user

router = APIRouter(prefix="/api/v1/deletion-ledger", tags=["CRM63 Deletion Ledger"])


# ---------------------------------------------------------------------------
# Request / Response models
# ---------------------------------------------------------------------------

class DeletionRequest(BaseModel):
    entity_type: str = Field(..., description="DOCUMENT | KNOWLEDGE_PASSAGE | CUSTOMER_DATA | TICKET")
    entity_id: str = Field(..., description="ID hoặc key của entity cần thu hồi/xóa")
    action: str = Field(..., description="WITHDRAW | DELETE_REQUEST | TOMBSTONE")
    reason: str = Field(..., min_length=10, description="Lý do thu hồi/xóa (bắt buộc, >= 10 ký tự)")
    audit_metadata: Optional[dict] = Field(default=None, description="Thông tin bổ sung audit")


class DeletionResponse(BaseModel):
    id: str
    entity_type: str
    entity_id: str
    action: str
    reason: str
    requested_by: str
    requested_at: str
    sla_deadline_at: str
    invalidated_at: Optional[str]
    status: str
    sla_met: Optional[bool]
    audit_metadata: dict
    message: str


# ---------------------------------------------------------------------------
# Role guard: chỉ ADMIN và MANAGER
# ---------------------------------------------------------------------------

def _require_admin_or_manager(current_user: dict = Depends(get_current_user)) -> dict:
    role = (current_user.get("role") or "").upper()
    if role not in {"ADMIN", "MANAGER"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Chỉ ADMIN hoặc MANAGER mới có quyền thực hiện thao tác này.",
        )
    return current_user


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post(
    "",
    response_model=DeletionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Tạo yêu cầu thu hồi/xóa dữ liệu",
    description=(
        "Ghi nhận yêu cầu thu hồi tài liệu hoặc xóa dữ liệu khách hàng vào sổ cái. "
        "Invalidation được thực hiện ngay lập tức (SLA ≤ 5 phút)."
    ),
)
def create_deletion_request(
    req: DeletionRequest,
    current_user: dict = Depends(_require_admin_or_manager),
) -> DeletionResponse:
    from app.services.deletion_ledger_service import request_deletion

    try:
        entry = request_deletion(
            entity_type=req.entity_type,
            entity_id=req.entity_id,
            action=req.action,
            reason=req.reason,
            requested_by=current_user.get("email") or current_user.get("sub") or "unknown",
            audit_metadata=req.audit_metadata,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))

    sla_met = entry.get("sla_met", True)
    return DeletionResponse(
        **{k: entry.get(k) for k in DeletionResponse.model_fields if k != "message"},
        message=(
            "Yêu cầu thu hồi đã được ghi nhận và invalidation hoàn tất (SLA đạt)."
            if sla_met
            else "CẢNH BÁO: invalidation hoàn tất nhưng vượt SLA 5 phút!"
        ),
    )


@router.get(
    "",
    response_model=List[DeletionResponse],
    summary="Tra cứu danh sách deletion ledger",
    description="Liệt kê các bản ghi sổ cái thu hồi/xóa. Chỉ ADMIN và MANAGER.",
)
def list_deletion_ledger(
    entity_type: Optional[str] = Query(None, description="Lọc theo entity_type"),
    ledger_status: Optional[str] = Query(None, alias="status", description="PENDING | COMPLETED | FAILED"),
    limit: int = Query(50, ge=1, le=500),
    current_user: dict = Depends(_require_admin_or_manager),
) -> list:
    from app.services.deletion_ledger_service import list_ledger_entries

    entries = list_ledger_entries(entity_type=entity_type, status=ledger_status, limit=limit)
    return [
        DeletionResponse(
            **{k: e.get(k) for k in DeletionResponse.model_fields if k != "message"},
            message="",
        )
        for e in entries
    ]


@router.get(
    "/{entry_id}",
    response_model=DeletionResponse,
    summary="Tra cứu bản ghi deletion ledger theo ID",
)
def get_deletion_ledger_entry(
    entry_id: str,
    current_user: dict = Depends(_require_admin_or_manager),
) -> DeletionResponse:
    from app.services.deletion_ledger_service import get_ledger_entry

    entry = get_ledger_entry(entry_id)
    if not entry:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Không tìm thấy deletion ledger entry: {entry_id}",
        )
    return DeletionResponse(
        **{k: entry.get(k) for k in DeletionResponse.model_fields if k != "message"},
        message="",
    )
