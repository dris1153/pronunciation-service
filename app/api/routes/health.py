"""Health-check route."""
from __future__ import annotations

from fastapi import APIRouter, Response

from app.core.config import get_settings
from app.models.schemas import HealthResponse
from app.services.v2.pronunciation_v2_service import get_pronunciation_v2_service

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse, summary="Health check")
async def health_check(response: Response) -> HealthResponse:
    try:
        model_loaded = get_pronunciation_v2_service() is not None
    except Exception:  # noqa: BLE001 - missing or corrupt model files
        model_loaded = False
    # 503 lets the orchestrator keep the previous container when the model is missing.
    if not model_loaded:
        response.status_code = 503

    return HealthResponse(
        status="ok" if model_loaded else "unavailable",
        version=get_settings().app_version,
        model_loaded=model_loaded,
    )
