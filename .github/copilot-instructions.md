# Copilot Instructions — Pronunciation Validation Service

## Architecture Overview

Layered FastAPI service: **API → Service → Model/Utils**. One pipeline (v2) scores pronunciation:
`Audio bytes → decode 16 kHz mono + peak-normalise → silence gate → ONNX phone CTC → numpy forced alignment of the g2p expected phones → GOP features + heard phones → learned scorer → response with word timing`

The original Wav2Vec2 pipeline (v1, `/api/v1/evaluate` and `/api/v1/transcribe`) was removed in 2.0.0; the last code with it is git tag `v1-final`. The service has no PyTorch, torchaudio or transformers dependency, and `tests/test_v2_no_torch_import.py` keeps it that way.

- **`app/api/`** — FastAPI routes, middleware, DI via `dependencies.py`. Routes in `routes/` sub-package.
  - `dependencies.py` — `verify_api_key` (API key auth) and `get_pronunciation_v2_svc` (service DI, `503` when the model files are missing).
  - `routes/health.py` — `GET /health` — public, no auth; `503` while the v2 model is not loaded.
  - `routes/pronunciation_v2.py` — `POST /api/v2/evaluate` — pronunciation evaluation.
  - `routes/ipa.py` — `GET /api/v1/text-analysis` — text → IPA conversion with per-word phoneme breakdown.
  - `routes/model_info.py` — `GET /api/v1/model-info` — public service metadata (phone model, limits, formats).
  - `upload.py` — upload and reference-text validation for `/evaluate`.
- **`app/services/`** — Business logic.
  - `ipa_service.py` — Text → IPA phonemes via `g2p_en` (ARPAbet→IPA mapping). Per-word g2p result cached via `_run_g2p()` with `@lru_cache(maxsize=2048)`.
  - `phoneme_align.py` — `_PHONEME_GROUPS`, `_phoneme_similarity` (1.0 match, 0.3 same group, 0.0 otherwise) and the similarity-weighted DP `_align_phonemes()` (capped at `_MAX_ALIGN_PHONEMES = 200` unless the caller raises it).
  - `scoring_rules.py` — level/feedback text, `_MISPRONUNCIATION_THRESHOLD` (60.0), `_detect_unexpected_breaks` (gap > 0.8 s) and `_detect_missing_breaks` (gap < 0.15 s at `, . ; : ? !`).
  - `v2/phone_model.py` — ONNX Runtime session → log-posteriors (20 ms frames; audio shorter than `MIN_SAMPLES` = 400 is rejected).
  - `v2/ctc_align.py` — numpy CTC forced alignment (Viterbi).
  - `v2/gop_features.py` — per-phone GOP features and greedy-decoded heard phones.
  - `v2/scorer.py` — numpy phone MLP + word/utterance ridge, weights from `scorer.json`.
  - `v2/analyser.py` — audio + text → `V2Analysis`.
  - `v2/pronunciation_v2_service.py` — gates (silence, `MIN_HEARD_RATIO` = 0.2), score curve `100 × (s/10)^1.4`, response assembly.
- `app/models/schemas.py` — All Pydantic v2 schemas in one file. The base response shape (`PronunciationResponse`, `WordResult`, `PhonemeResult`) plus the V2 subclasses that add `start_ms`/`end_ms`; `ErrorType` enum (None, Mispronunciation, Omission, Insertion, UnexpectedBreak, MissingBreak); `GOPResult`/`WordGOP` carry word frame spans for break detection.
- **`app/core/`** — Settings (`pydantic-settings` from `.env` via absolute path), loguru logging setup, shared constants
  - `constants.py` — Single source of truth for audio upload limits (`MAX_UPLOAD_BYTES`, `MAX_UPLOAD_MB`) and MIME types (`ALLOWED_AUDIO_TYPES`, `SUPPORTED_AUDIO_FORMATS`). Used by route validation and `/model-info`.
  - `concurrency.py` — `inference_semaphore()` limits concurrent inference to `MAX_CONCURRENT_INFERENCES` (0 = auto, cores − 1 capped at 4); extra requests queue, then `503` with `Retry-After`. `threads_per_slot()` sets the ONNX Runtime intra-op threads.
- **`app/utils/`** — Pure functions for audio I/O and text normalisation
  - `audio.py` — `load_audio_from_bytes`, `normalize_audio`, `validate_audio_duration`, `is_silent(waveform, threshold=0.01)` — RMS energy silence check. Use before expensive inference.
  - `text.py` — `normalise_text`, `text_to_words`, `validate_reference_text`.
- **`app/application.py`** — App factory (`create_app()`) with a lifespan that preloads the IPA and v2 services and warms up the audio decoder. A missing v2 model never stops startup.

## Key Patterns

### Singleton services via `@lru_cache`

Every service has a `get_*` function decorated with `@lru_cache` that returns a singleton (`get_ipa_service`, `get_v2_analyser`, `get_pronunciation_v2_service`). Services accept optional dependencies in `__init__` for testability.

### Configuration

All settings come from `app/core/config.py` → `Settings(BaseSettings)` loaded from `.env`. The `.env` path is resolved as an absolute path: `Path(__file__).resolve().parent.parent.parent / ".env"` — never a relative path. Access via `get_settings()`. An unknown key in `.env` fails startup (`extra_forbidden`).

Key vars: `PHONE_MODEL_DIR`, `PHONE_MODEL_INT8`, `AUDIO_SAMPLE_RATE`, `API_KEY`, `MAX_CONCURRENT_INFERENCES`.

### API Key Authentication

- `app/api/dependencies.py` exposes `verify_api_key` dependency using `APIKeyHeader(name="X-API-Key")`.
- When `API_KEY` env var is empty → enforcement is disabled (local dev convenience).
- When set → missing header returns **401**, wrong value returns **403**.
- Applied via `Depends(verify_api_key)` on protected routes (`POST /api/v2/evaluate`, `GET /api/v1/text-analysis`).
- `/health` and `/api/v1/model-info` endpoints are **not** protected — must remain public.

### Phoneme inventory is critical data

- `ipa_service.py` contains `_ARPABET_TO_IPA` (ARPAbet → IPA) — used for text→IPA conversion
- `phoneme_align.py` contains `_PHONEME_GROUPS` (IPA phoneme similarity groups)
- The phone model's `vocab.json` and the scorer's phone one-hot (`scorer.PHONES`) use the same set
- All of them cover exactly **41 IPA symbols** and **must stay in sync**; changing the inventory means retraining the phone model and `scorer.json` (`docs/training.md`)

### NLTK data auto-download

`ipa_service.py` has `_ensure_nltk_data()` that auto-downloads `averaged_perceptron_tagger_eng` before `g2p_en` init. If adding new NLTK-dependent features, follow this pattern.

### Word-level error classification

`PronunciationV2Service._word_result()`:

- no phone of the word heard → `ErrorType.OMISSION`
- word score < `_MISPRONUNCIATION_THRESHOLD` (60.0, same as Azure) → `ErrorType.MISPRONUNCIATION`
- otherwise `ErrorType.NONE`; then `_detect_unexpected_breaks` / `_detect_missing_breaks` on the aligned word spans may override it with `UnexpectedBreak` / `MissingBreak`
- `Insertion` is never set on words

### Scores

Scores are learned, not formulas: the scorer predicts phone (0-2), word and utterance (0-10) scores trained on speechocean762 expert labels. `is_correct_ipa` = phone score ≥ `mdd_threshold` (1.48, in `scorer.json`). Utterance scores go through `remap_score` (`100 × (s/10)^1.4`). Details: `docs/scoring-v2.md`, `docs/scoring-constants.md`.

`tests/test_v2_golden.py` pins the full `/api/v2/evaluate` output for seven sanity cases. Regenerate `tests/fixtures/v2_golden.json` only for an intended scoring change.

## Deployment

### Railway / Coolify

- Config: `railway.toml` — uses Dockerfile builder, health check on `/health`, 120s timeout.
- Railway injects `$PORT` at runtime — pydantic-settings reads it natively into `Settings.port`.
- `CMD ["python", "main.py"]` — uvicorn binds to `Settings.port`, no shell expansion needed.
- The v2 model files are **baked into the image** at build time by `download_model.py` from the Hugging Face repo in the `V2_MODEL_REPO` build arg; the build fails without it.
- Environment variables are set in the platform dashboard (never shipped in `.env` inside the image).
- `.dockerignore` excludes `data/`, `.env`, `__pycache__/`, `.git/` from build context.

## Development

- **Python 3.11** required (type syntax `X | None`, `list[str]`)
- **Run**: `python main.py`
- **Production**: one uvicorn worker (every worker loads its own copy of the model)
- **Tests**: `pytest tests/ -q` — about 290 tests, async tests use `pytest-asyncio` with `asyncio_mode = "auto"`
- **Formatting**: Black (line-length=100), Ruff for linting (`E`, `F`, `I`, `W` rules)
- **Logging**: Use `from loguru import logger` everywhere, never `print()` or stdlib `logging`

## Code Conventions

- All modules start with `from __future__ import annotations`
- Use type hints everywhere; prefer `X | None` over `Optional[X]`
- Pydantic models use `Field(...)` with descriptions for API docs
- API routes go in `app/api/routes/` and are registered in `app/application.py`
- Audio is always processed as 16kHz mono float32 numpy arrays
- No PyTorch, torchaudio or transformers under `app/` (training lives in `training/` with its own venv)
- Never commit real `API_KEY` values — use `.env.example` for documentation
