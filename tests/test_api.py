"""Tests for all API endpoints (mocked services where needed)."""
from __future__ import annotations

import io
from unittest.mock import MagicMock, patch

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.dependencies import verify_api_key
from app.application import create_app

# ── Fixtures ─────────────────────────────────────────────────────────────────


@pytest.fixture
def app():
    """Create app with auth disabled via dependency_overrides."""
    application = create_app()
    application.dependency_overrides[verify_api_key] = lambda: None
    return application


@pytest.fixture
def app_no_override():
    """Create app WITHOUT auth override — for auth enforcement tests."""
    return create_app()


@pytest.fixture(autouse=True)
def v2_loaded(monkeypatch):
    """/health reports the v2 model as loaded unless a test says otherwise."""
    monkeypatch.setattr("app.api.routes.health.get_pronunciation_v2_service", lambda: object())


@pytest.fixture
async def client(app):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


@pytest.fixture
async def raw_client(app_no_override):
    """Client without auth override."""
    transport = ASGITransport(app=app_no_override)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


# ── Health endpoint ──────────────────────────────────────────────────────────


class TestHealthEndpoint:
    @pytest.mark.asyncio
    async def test_returns_200(self, client: AsyncClient):
        resp = await client.get("/health")
        assert resp.status_code == 200

    @pytest.mark.asyncio
    async def test_body_contains_status(self, client: AsyncClient):
        resp = await client.get("/health")
        data = resp.json()
        assert data["status"] == "ok"
        assert data["model_loaded"] is True
        assert "version" in data

    @pytest.mark.asyncio
    async def test_503_when_v2_model_missing(self, client: AsyncClient, monkeypatch):
        def missing():
            raise FileNotFoundError("model.int8.onnx")

        monkeypatch.setattr("app.api.routes.health.get_pronunciation_v2_service", missing)
        resp = await client.get("/health")
        assert resp.status_code == 503
        assert resp.json()["model_loaded"] is False


# ── Model-info endpoint ─────────────────────────────────────────────────────


class TestModelInfoEndpoint:
    @pytest.mark.asyncio
    async def test_returns_200(self, client: AsyncClient):
        resp = await client.get("/api/v1/model-info")
        assert resp.status_code == 200

    @pytest.mark.asyncio
    async def test_body_shape(self, client: AsyncClient):
        data = (await client.get("/api/v1/model-info")).json()
        assert data["phone_model"].endswith(".onnx")
        assert "supported_formats" in data
        assert isinstance(data["supported_formats"], list)
        assert "max_upload_mb" in data
        assert "sample_rate" in data


# ── Text-analysis endpoint ──────────────────────────────────────────────────


class TestTextAnalysisEndpoint:
    @pytest.mark.asyncio
    async def test_returns_200_with_valid_text(self, client: AsyncClient):
        resp = await client.get("/api/v1/text-analysis", params={"text": "hello"})
        assert resp.status_code == 200

    @pytest.mark.asyncio
    async def test_body_contains_words(self, client: AsyncClient):
        resp = await client.get("/api/v1/text-analysis", params={"text": "hello world"})
        data = resp.json()
        assert "ipa" in data
        assert "words" in data
        assert len(data["words"]) == 2

    @pytest.mark.asyncio
    async def test_missing_text_param(self, client: AsyncClient):
        resp = await client.get("/api/v1/text-analysis")
        assert resp.status_code == 422

    @pytest.mark.asyncio
    async def test_word_detail_has_phonemes(self, client: AsyncClient):
        resp = await client.get("/api/v1/text-analysis", params={"text": "cat"})
        data = resp.json()
        word = data["words"][0]
        assert "ipa" in word
        assert "phonemes" in word
        assert isinstance(word["phonemes"], list)


# ── Evaluate endpoint ───────────────────────────────────────────────────────


class TestEvaluateEndpoint:
    @pytest.mark.asyncio
    async def test_no_audio_returns_422(self, client: AsyncClient):
        resp = await client.post(
            "/api/v2/evaluate", data={"reference_text": "hello"}
        )
        assert resp.status_code == 422

    @pytest.mark.asyncio
    async def test_empty_reference_rejected(self, client: AsyncClient):
        # Empty reference is rejected before audio is read — null bytes OK here.
        audio = io.BytesIO(b"\x00" * 100)
        resp = await client.post(
            "/api/v2/evaluate",
            data={"reference_text": ""},
            files={"audio": ("test.wav", audio, "audio/wav")},
        )
        assert resp.status_code in (400, 422)

    @pytest.mark.asyncio
    async def test_wrong_content_type_rejected(self, client: AsyncClient):
        resp = await client.post(
            "/api/v2/evaluate",
            content=b"not multipart",
            headers={"Content-Type": "application/json"},
        )
        assert resp.status_code in (400, 422)


# ── Auth enforcement ─────────────────────────────────────────────────────────


class TestAuthEnforcement:
    """When API_KEY is set, protected routes must reject missing / wrong keys."""

    @pytest.mark.asyncio
    @patch("app.api.dependencies.get_settings")
    async def test_evaluate_401_without_key(self, mock_settings, raw_client: AsyncClient):
        mock_settings.return_value = MagicMock(api_key="secret123")
        audio = io.BytesIO(b"\x00" * 100)
        resp = await raw_client.post(
            "/api/v2/evaluate",
            data={"reference_text": "hello"},
            files={"audio": ("test.wav", audio, "audio/wav")},
        )
        assert resp.status_code in (401, 403, 422)

    @pytest.mark.asyncio
    async def test_health_always_public(self, raw_client: AsyncClient):
        resp = await raw_client.get("/health")
        assert resp.status_code == 200

    @pytest.mark.asyncio
    async def test_model_info_always_public(self, raw_client: AsyncClient):
        resp = await raw_client.get("/api/v1/model-info")
        assert resp.status_code == 200
