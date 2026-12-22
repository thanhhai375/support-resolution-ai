"""API router cho Copilot Engine độc lập (Task CRM-28 & Postman TC-21 - TC-25)."""

from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.main import get_db
from app.api.deps import require_role

from app.schemas.copilot import CopilotAnalyzeRequest, SupportPackageOut
from app.services.copilot_engine import (
    DEFAULT_MODEL_VERSION,
    MAX_INPUT_TOKENS,
    MAX_OUTPUT_TOKENS,
    run_copilot_pipeline,
    strip_internal_citation_tags,
)

router = APIRouter(prefix="/api/copilot", tags=["Copilot Engine"])


@router.get("/settings", dependencies=[Depends(require_role("knowledge_steward", "administrator"))])
def get_copilot_settings():
    return {
        "model_version": DEFAULT_MODEL_VERSION,
        "max_input_tokens": MAX_INPUT_TOKENS,
        "max_output_tokens": MAX_OUTPUT_TOKENS,
    }


@router.post("/analyze", response_model=SupportPackageOut)
async def analyze_copilot_request(
    payload: CopilotAnalyzeRequest,
    db: AsyncSession = Depends(get_db),
):
    """Phân tích nội dung ticket độc lập và sinh Support Package chuẩn SongNhat RFP.

    Sử dụng Retriever thực (CRM-43) để truy xuất dữ liệu từ bảng knowledge_passages.
    Hỗ trợ kiểm thử Postman TC-21, TC-22, TC-23, TC-24, TC-25.
    """
    if not payload.ticket_description or not payload.ticket_description.strip():
        raise HTTPException(status_code=422, detail="Field 'ticket_description' is required")
    package = await run_copilot_pipeline(
        ticket_description=payload.ticket_description,
        ticket_id=payload.ticket_id,
        db=db,
        product_id=payload.product_id,
        limit=payload.limit or 3,
        internal_notes=payload.internal_notes,
        approved_commercial_decision=payload.approved_commercial_decision,
    )
    clean_draft = strip_internal_citation_tags(
        package.draft_response or package.customer_draft or package.draft
    )
    package.draft = clean_draft
    package.customer_draft = clean_draft
    package.draft_response = clean_draft
    if not (package.is_hazard_escalated and package.draft_reply == ""):
        package.draft_reply = strip_internal_citation_tags(package.draft_reply or clean_draft)
    return package
