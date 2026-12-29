"""RFP Dashboard Summary API Router (CRM-115: DAT 02/08, REV 02/05, OPS 02/06, Section 2).

Exposes:
  - `GET /api/v1/dashboard/summary` — accessible to all authenticated roles;
    governance/budget/cost & kill-switch fields in `operations_health` are disclosed
    only to `MANAGER` (`knowledge_steward`) and `ADMIN` (`administrator`).

Preserves 100% backward compatibility with `GET /api/v1/admin/dashboard/kpis` in `admin.py`.
"""
from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.main import get_db
from app.repositories import revocation_repository, ticket_repository
from app.services import auth_service

router = APIRouter(prefix="/api/v1/dashboard", tags=["Dashboard"])

_GOVERNANCE_ROLES = frozenset(
    {"manager", "admin", "knowledge_steward", "administrator"}
)


def _can_view_governance_details(current_user: dict[str, Any]) -> bool:
    role = str(current_user.get("role") or "").strip().lower()
    return role in _GOVERNANCE_ROLES


@router.get(
    "/summary",
    summary="Tổng hợp dữ liệu Dashboard chuẩn RFP (CRM-115)",
)
async def get_dashboard_summary(
    response: Response,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
) -> Dict[str, Any]:
    """Return real PostgreSQL aggregations across 4 blocks: `kpis`, `priority_queue`,
    `outcome_lifecycle` (9 REV 05 states), and `operations_health`.
    """
    response.headers["Cache-Control"] = "no-store"
    try:
        return await ticket_repository.get_dashboard_summary(
            db,
            include_governance_details=_can_view_governance_details(current_user),
            current_user=current_user,
        )
    except (
        revocation_repository.RevocationStoreUnavailableError,
        auth_service.PolicyServiceUnavailableError,
    ) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
