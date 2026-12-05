"""Model information API routes."""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter

from app.core.config import get_settings
from app.core.constants import MAX_UPLOAD_MB, SUPPORTED_AUDIO_FORMATS
from app.models.schemas import ModelInfoResponse

router = APIRouter(prefix="/api/v1", tags=["info"])


@router.get(
    "/model-info",
    response_model=ModelInfoResponse,
    summary="Service and model information",
    description=(
        "Return metadata about the running service: phone model, "
        "audio constraints, and supported formats. "
        "This endpoint is public — no API key required."
    ),
)
async def model_info() -> ModelInfoResponse:
    """Return service metadata and capabilities."""
    settings = get_settings()

    return ModelInfoResponse(
        app_name=settings.app_name,
        app_version=settings.app_version,
        phone_model=f"{Path(settings.phone_model_dir).name}/"
        f"{'model.int8.onnx' if settings.phone_model_int8 else 'model.onnx'}",
        sample_rate=settings.audio_sample_rate,
        max_duration_sec=settings.audio_max_duration_sec,
        max_upload_mb=MAX_UPLOAD_MB,
        supported_formats=SUPPORTED_AUDIO_FORMATS,
    )
