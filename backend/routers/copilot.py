"""API router cho cấu hình Copilot Engine (CRM-28 / CRM-147: đã dọn bỏ route trùng POST /api/copilot/analyze)."""

from fastapi import APIRouter, Depends

from app.api.deps import require_role
from app.services.copilot_engine import (
    DEFAULT_MODEL_VERSION,
    MAX_INPUT_TOKENS,
    MAX_OUTPUT_TOKENS,
)

router = APIRouter(prefix="/api/copilot", tags=["Copilot Engine"])


@router.get("/settings", dependencies=[Depends(require_role("knowledge_steward", "administrator"))])
def get_copilot_settings():
    return {
        "model_version": DEFAULT_MODEL_VERSION,
        "max_input_tokens": MAX_INPUT_TOKENS,
        "max_output_tokens": MAX_OUTPUT_TOKENS,
    }
