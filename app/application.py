"""FastAPI application factory."""
from __future__ import annotations

import os
import sys
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator

from fastapi import FastAPI
from loguru import logger

from app.api.middleware import register_middleware
from app.api.routes import (
    health_router,
    ipa_router,
    model_info_router,
    pronunciation_v2_router,
)
from app.core.config import get_settings
from app.core.logging import setup_logging


# ── Worker count guard (Phase 02 / Finding 3) ───────────────────────────────
# Runs at module import time so multi-worker invocations crash before any
# model is loaded (every worker would load its own copy).


def _detect_worker_count() -> int:
    sources: list[str | None] = [
        os.environ.get("WEB_CONCURRENCY"),
        os.environ.get("UVICORN_WORKERS"),
        os.environ.get("GUNICORN_WORKERS"),
    ]
    for flag in ("--workers", "-w"):
        if flag in sys.argv:
            idx = sys.argv.index(flag)
            if idx + 1 < len(sys.argv):
                sources.append(sys.argv[idx + 1])
    counts = [int(s) for s in sources if s and s.isdigit()]
    return max(counts) if counts else 1


_worker_count = _detect_worker_count()
if _worker_count > 1:
    raise RuntimeError(
        f"Detected {_worker_count} workers but each loads its own copy of the models. "
        f"Run with a single worker (WEB_CONCURRENCY=1, no --workers/-w flag) "
        f"to avoid OOM. Sources checked: WEB_CONCURRENCY, UVICORN_WORKERS, "
        f"GUNICORN_WORKERS, sys.argv."
    )


def _verify_writable_dirs() -> None:
    """Verify /tmp (or TMPDIR) is writable (ffmpeg decodes through temp files).

    Aborts startup loudly via :class:`RuntimeError` if not — better to crash
    early in container logs than fail at first request with a confusing
    PermissionError mid-inference.
    """
    for path in [os.environ.get("TMPDIR", "/tmp")]:
        try:
            p = Path(path)
            p.mkdir(parents=True, exist_ok=True)
            test_file = p / f"_smoke_{os.getpid()}.tmp"
            test_file.write_bytes(b"x" * 1024)
            test_file.read_bytes()
            test_file.unlink()
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(
                f"Required directory {path!r} not writable: {exc}"
            ) from exc


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Startup / shutdown lifecycle."""
    setup_logging()
    settings = get_settings()
    logger.info("Starting {} v{}", settings.app_name, settings.app_version)

    # Verify writable dirs before model load — surfaces non-root perm issues
    # immediately rather than mid-request.
    _verify_writable_dirs()

    from app.core.concurrency import _resolve_concurrency, threads_per_slot

    logger.info(
        "Concurrent inference slots: {} | threads per slot: {}",
        _resolve_concurrency(),
        threads_per_slot(),
    )

    # Emit API key warning after logging is configured (not at import time)
    from app.api.dependencies import warn_if_api_key_disabled
    warn_if_api_key_disabled()

    # Pre-load models so the first request isn't slow
    logger.info("Pre-loading models …")
    from app.services.ipa_service import get_ipa_service

    get_ipa_service()
    try:
        from app.services.v2.pronunciation_v2_service import get_pronunciation_v2_service

        warm_start = time.perf_counter()
        get_pronunciation_v2_service().warm_up()
        logger.info("v2 warm-up inference: {:.0f} ms", (time.perf_counter() - warm_start) * 1000)
    except Exception as exc:  # noqa: BLE001 - keep serving so /health can report the 503
        logger.error(
            "v2 model load or warm-up failed (/health answers 503 if the load failed): {!r}", exc
        )
    from app.utils.audio import warm_up_audio_decoder

    warm_up_audio_decoder()
    logger.info("Models loaded ✓")

    # Warn early if MP3/OGG/WebM cannot be decoded (ffmpeg missing, or killed by its sandbox)
    from app.utils.audio import _resolve_ffmpeg_path, check_compressed_decode

    problem = check_compressed_decode()
    if problem:
        logger.warning("MP3, OGG and WebM uploads will fail: {}", problem)
    else:
        logger.info("ffmpeg sandboxed decode OK: {}", _resolve_ffmpeg_path())

    yield  # ← application is running

    logger.info("Shutting down …")


def create_app() -> FastAPI:
    """Build and return the configured FastAPI application."""
    settings = get_settings()

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "REST API for evaluating English pronunciation quality. "
            "Provides IPA phoneme comparison and Goodness-of-Pronunciation (GOP) scoring."
        ),
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )

    register_middleware(app)

    # Register routers
    app.include_router(health_router)
    app.include_router(pronunciation_v2_router)
    app.include_router(ipa_router)
    app.include_router(model_info_router)

    return app
