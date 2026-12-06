<!-- doc-id: docs-structure | rev: 93d189c6 -->
# Project Structure

> Pronunciation Validation Service — directory layout & file descriptions

```
pronunciation-service/
│
├── main.py                     # Entry point — uvicorn bootstrap, reads PORT from Settings
├── requirements.txt            # Pinned Python dependencies (service venv, CPU)
├── pyproject.toml              # Black/Ruff/pytest config
├── Dockerfile                  # Production image — downloads the v2 files from the HF repo (no PyTorch)
├── nixpacks.toml               # Coolify/nixpacks build (same model step)
├── railway.toml                # Railway config — Dockerfile builder, health check, restart policy
├── download_model.py           # Build-time download of the v2 files from V2_MODEL_REPO (required)
├── index.html                  # Standalone single-page docs (EN/VI/ZH/JA/ES), summary of README + docs/
├── LICENSE, NOTICE             # Apache-2.0 and third-party credits
├── README.md                   # Overview and quick start
├── .env.example                # Template for .env with all supported variables
├── .dockerignore               # Excludes data/, .env, .venv-train/, ...
├── .github/                    # AI coding assistant rules & project conventions
├── docs/                       # Documentation (see docs/README.md)
├── training/                   # Offline training/export of the v2 models (own CUDA venv)
├── scripts/                    # speechocean762 evaluation harness, sanity set, HF upload
├── debugs/                     # Latency / memory benchmark
├── app/
│   ├── __init__.py
│   ├── application.py          # FastAPI app factory (create_app) + lifespan (model preload)
│   │
│   ├── api/                    # ── API Layer ──
│   │   ├── __init__.py
│   │   ├── dependencies.py     # DI: verify_api_key, get_pronunciation_v2_svc (503 if model missing)
│   │   ├── middleware.py       # CORS + rate limit + global exception handlers
│   │   ├── upload.py           # Upload + reference-text validation
│   │   └── routes/
│   │       ├── __init__.py     # Re-exports all routers (health, ipa, model_info, pronunciation_v2)
│   │       ├── health.py       # GET /health — public, no auth, 503 while the v2 model is not loaded
│   │       ├── pronunciation_v2.py # POST /api/v2/evaluate — protected, with word timing
│   │       ├── ipa.py          # GET /api/v1/text-analysis — text→IPA, protected
│   │       └── model_info.py   # GET /api/v1/model-info — public service metadata
│   │
│   ├── core/                   # ── Core / Config ──
│   │   ├── __init__.py
│   │   ├── config.py           # pydantic-settings Settings class, .env via absolute path
│   │   ├── concurrency.py      # Shared asyncio.Semaphore — limits concurrent ML inference
│   │   │                       #   inference_semaphore() singleton via @lru_cache
│   │   │                       #   max_concurrent_inferences from Settings (0 = auto)
│   │   │                       #   Extra requests queue, then 503 with Retry-After
│   │   │                       #   threads_per_slot() → ONNX Runtime intra-op threads
│   │   ├── constants.py        # Shared constants: ALLOWED_AUDIO_TYPES, MAX_UPLOAD_BYTES,
│   │   │                       #   MAX_UPLOAD_MB, SUPPORTED_AUDIO_FORMATS (single source of truth)
│   │   └── logging.py          # loguru setup (sink, format, level from settings)
│   │
│   ├── models/                 # ── Data Models ──
│   │   ├── __init__.py
│   │   └── schemas.py          # All Pydantic v2 schemas: request, response, enums
│   │                           #   PronunciationLevel (enum), ErrorType (enum),
│   │                           #   PhonemeResult (phoneme IPA + score),
│   │                           #   WordResult (unified word with error_type),
│   │                           #   WordGOP (with start_frame/end_frame timing),
│   │                           #   GOPResult (with sample_rate/total_frames metadata),
│   │                           #   EvaluationResult, PronunciationResponse
│   │                           #     (accuracy_score, completeness_score, fluency_score,
│   │                           #      prosody_score, overall_score),
│   │                           #   HealthResponse, WordIPADetail, IPAConvertResponse,
│   │                           #   *V2 subclasses (start_ms/end_ms), ModelInfoResponse, ErrorResponse
│   │
│   ├── services/               # ── Business Logic ──
│   │   ├── __init__.py
│   │   ├── ipa_service.py      # g2p_en text→IPA, _ARPABET_TO_IPA mapping (41 IPA symbols)
│   │   │                       #   _ensure_nltk_data() auto-downloads tagger
│   │   │                       #   Per-word g2p cached via @lru_cache(maxsize=2048)
│   │   │                       #   Singleton via @lru_cache → get_ipa_service()
│   │   ├── phoneme_align.py    # _PHONEME_GROUPS (41 IPA, synced with ipa_service), _phoneme_similarity,
│   │   │                       #   similarity-weighted DP alignment (float64, ε=1e-6, max_phonemes argument)
│   │   ├── scoring_rules.py    # Level/feedback text, mispronunciation threshold (60),
│   │   │                       #   unexpected (>0.8s) and missing (<0.15s at punctuation) breaks
│   │   └── v2/                 # ── Phoneme-native pipeline (no torch import) ──
│   │       ├── phone_model.py  # ONNX HuBERT phone CTC → log-posteriors; checks model files exist
│   │       ├── ctc_align.py    # numpy CTC Viterbi forced alignment (parity vs recorded torchaudio paths)
│   │       ├── gop_features.py # Per-phone GOP features (LPP, LPR, duration), heard phones
│   │       ├── scorer.py       # numpy phone MLP + word/utterance ridge heads (scorer.json)
│   │       ├── analyser.py     # audio + reference text → V2Analysis
│   │       └── pronunciation_v2_service.py  # response assembly, speech gates, score curve
│   │
│   └── utils/                  # ── Pure Utility Functions ──
│       ├── __init__.py
│       ├── audio.py            # load_audio_from_bytes (librosa), normalize, validate duration
│       │                       #   is_silent(waveform, threshold=0.01) — RMS energy check
│       └── text.py             # normalise_text, text_to_words, validate_reference_text
│
├── tests/                      # ── Test Suite (pytest + pytest-asyncio, ~290 tests) ──
│   ├── conftest.py             # Shared fixtures (async client, sample audio)
│   ├── test_api.py, test_api_v2.py                 # Endpoint integration tests
│   ├── test_phoneme_align.py, test_scoring_rules.py # Shared alignment and scoring rules
│   ├── test_pronunciation_v2_service.py            # v2 response assembly, gates, score curve
│   ├── test_v2_ctc_align.py, test_v2_gop_features.py, test_v2_scorer.py,
│   │   test_v2_model_files.py, test_v2_no_torch_import.py   # v2 components, no torch in the app
│   ├── test_v2_golden.py       # Pins the /api/v2/evaluate output (fixtures/v2_golden.json)
│   ├── test_scoring_sanity.py  # Score bands over tests/sanity_dataset, noise gate
│   └── ...                     # audio, auth, rate limit, concurrency, IPA, metrics, docs sync
│
└── data/                       # Model files and datasets (git-ignored)
```

## Layer Responsibilities

| Layer           | Location                | Responsibility                                              |
| --------------- | ----------------------- | ----------------------------------------------------------- |
| **Entry**       | `main.py`               | Bootstrap uvicorn, read `Settings.port`                     |
| **App Factory** | `app/application.py`    | Build FastAPI app, register routers, lifespan model preload |
| **API**         | `app/api/`              | Routes, middleware, dependency injection                    |
| **Services**    | `app/services/`         | Inference (ONNX), alignment, scoring                        |
| **Models**      | `app/models/schemas.py` | Pydantic v2 request/response schemas                        |
| **Core**        | `app/core/`             | Settings (pydantic-settings), constants, logging (loguru)   |
| **Utils**       | `app/utils/`            | Pure functions — audio I/O, text processing                 |
| **Tests**       | `tests/`                | pytest + pytest-asyncio, ~290 tests, `asyncio_mode = "auto"` |
| **Training**    | `training/`             | Offline training/export of the v2 models, not imported by `app/` |
| **Scripts**     | `scripts/`              | speechocean762 harness, sanity set, HF upload |

## Key Singleton Pattern

Every service exposes a `get_*_service()` factory decorated with `@lru_cache`:

```
get_ipa_service()            → IPAService (singleton)
get_v2_analyser()            → V2Analyser (ONNX model + g2p, singleton)
get_pronunciation_v2_service() → PronunciationV2Service (singleton)
```

Services accept optional dependencies in `__init__` for testability — when `None` is passed, they fall back to the singleton getter.

## Configuration Chain

```
.env  ─→  pydantic-settings (absolute path)  ─→  Settings  ─→  get_settings() (@lru_cache)
                                                       │
                                               Used by: services, routes, main.py
```

Important env vars: `PORT`, `API_KEY`, `LOG_LEVEL`, `DEBUG`, `PHONE_MODEL_DIR`, `PHONE_MODEL_INT8`, `MAX_CONCURRENT_INFERENCES`. Full list: [configuration.md](configuration.md).
