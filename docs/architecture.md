<!-- doc-id: docs-architecture | rev: 2c88720b -->
# Architecture

## System overview

```mermaid
flowchart LR
    client["Client / product backend"] -->|"audio + reference_text<br/>X-API-Key"| mw
    subgraph svc["FastAPI service (one process, one worker)"]
        mw["Middleware<br/>CORS, rate limit, timeout, request id"] --> val["Auth + upload validation<br/>app/api/upload.py"]
        val --> sem["Inference semaphore<br/>queue, 503 when full"]
        sem --> v2["v2 pipeline<br/>ONNX phone CTC, GOP features, learned scorer"]
        mw --> misc["text-analysis,<br/>model-info, health"]
    end
    v2 --> w2[("model.int8.onnx, vocab.json, scorer.json<br/>from the HF repo at build time")]
```

Everything runs in one process because the model is loaded once; extra uvicorn workers would each load their own copy. CPU inference is bounded by a semaphore (`MAX_CONCURRENT_INFERENCES`), and the blocking work runs in a worker thread so the event loop stays free.

## The v2 pipeline

```mermaid
flowchart TB
    a2["Audio"] --> b2["HuBERT phone CTC<br/>41 IPA phones"]
    t2["Reference text"] --> c2["g2p to expected phones"]
    b2 --> d2["Forced alignment of the<br/>expected phones"]
    c2 --> d2
    d2 --> e2["GOP features + heard phones"]
    e2 --> f2["Learned scorer<br/>trained on expert scores"]
```

Each expected phone is scored from phone posteriors; utterance fluency and prosody are learned from alignment features (no pitch tracker). Runtime is ONNX Runtime (INT8) and numpy: the service has no PyTorch dependency. The original Wav2Vec2 pipeline (v1: word ASR, letter posteriors, hand-tuned formulas) was removed in 2.0.0; the last code with it is git tag `v1-final`.

## One v2 request

```mermaid
sequenceDiagram
    participant C as Client
    participant R as Route /api/v2/evaluate
    participant Q as Inference semaphore
    participant S as V2 service (worker thread)
    participant O as ONNX phone model
    participant Sc as Scorer
    C->>R: audio, reference_text, X-API-Key
    R->>R: rate limit, API key, validate text, size, MIME, duration
    alt invalid input
        R-->>C: 400 / 401 / 403 / 422 / 429
    end
    R->>R: get V2 service
    alt model files missing or corrupt
        R-->>C: 503
    end
    R->>Q: wait for a slot (up to 60 s)
    alt queue timeout
        Q-->>C: 503 Retry-After
    end
    Q->>S: run in thread
    S->>S: decode audio, silence check
    S->>O: waveform
    O-->>S: log-posteriors
    S->>S: align expected phones, GOP features, heard phones
    alt silent, or under 20% of expected phones heard
        S-->>C: 200 zero-score response
    else speech found
        S->>Sc: per-phone features
        Sc-->>S: phone, word, utterance scores
        S-->>C: 200 response with word start_ms / end_ms
    end
```

Value errors from the service (audio too short, reference with no pronounceable word) become `400`; anything unexpected becomes `500` with a generic message.

## Startup

```mermaid
flowchart TD
    s0["lifespan start"] --> s1["Check TMPDIR is writable"]
    s1 --> s3["Warn if API_KEY is empty"]
    s3 --> s4["Preload IPA (g2p)"]
    s4 --> s5{"Preload v2"}
    s5 -->|ok| s6["Warm up audio decoder, ffmpeg check"]
    s5 -->|"any error"| s5w["Log error; /health and /api/v2 answer 503"] --> s6
    s6 --> s7["Serve"]
```

A broken or missing v2 model never stops startup: the process serves `503` on `/health`, so the orchestrator keeps the previous container.

## Code layout

```
app/
  application.py            FastAPI factory + lifespan (model preload)
  api/
    routes/                 health, ipa, model_info, pronunciation_v2
    dependencies.py         API key, v2 service lookup (503 when missing)
    middleware.py           CORS, rate limit, timeout, exception handlers
    upload.py               upload + reference text validation
  core/                     config (pydantic-settings), concurrency, constants, logging
  models/schemas.py         Pydantic schemas (base response shape + V2 subclasses)
  services/
    ipa_service.py          text to IPA (g2p_en), used by text-analysis and v2
    phoneme_align.py        phone similarity groups + DP alignment
    scoring_rules.py        level/feedback, error types, break detection
    v2/
      phone_model.py        ONNX session -> log-posteriors
      ctc_align.py          numpy CTC forced alignment
      gop_features.py       GOP features, heard phones
      scorer.py             numpy phone MLP + word/utterance ridge
      analyser.py           audio + text -> V2Analysis
      pronunciation_v2_service.py   response assembly, gates, score curve
  utils/                    audio I/O, text normalisation
training/                   offline training and export (own CUDA venv, not imported by app/)
scripts/                    evaluation harness, sanity set, HF upload
debugs/                     benchmark and diagnostics
tests/                      pytest suite (+ synthetic sanity recordings)
```

Details per file: [structure.md](structure.md).
