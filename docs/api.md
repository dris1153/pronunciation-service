<!-- doc-id: docs-api | rev: 10ebc3ec -->
# API Reference

Interactive docs: `GET /docs` (Swagger UI) and `GET /redoc`. This page is the written reference.

| Endpoint | Auth | Purpose |
| --- | --- | --- |
| `GET /health` | no | Liveness and model-loaded flag (`503` while the model is not loaded) |
| `GET /docs` | no | Swagger UI |
| `GET /api/v1/model-info` | no | Service metadata and limits |
| `POST /api/v2/evaluate` | yes | Pronunciation score (phone CTC + learned scorer), with word timing |
| `GET /api/v1/text-analysis` | yes | Text to IPA with per-word phonemes |

Removed in 2.0.0 (now `404`): `POST /api/v1/evaluate` and `POST /api/v1/transcribe`. Use `POST /api/v2/evaluate`; the last code with them is git tag `v1-final`.

## Authentication

Protected endpoints require an `X-API-Key` header.

| Behaviour          | Condition                                          |
| ------------------ | -------------------------------------------------- |
| Auth **disabled**  | `API_KEY` env var is empty (local dev convenience) |
| `401 Unauthorized` | Header missing when `API_KEY` is set               |
| `403 Forbidden`    | Header present but value doesn't match             |
| ✅ Proceed         | Header matches `API_KEY`                           |

> **Note:** When `API_KEY` is empty, a warning is logged **once at startup** (not per request) to remind you to set it before deploying.

```bash
# Generate a strong key
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Per-end-user quotas, `X-Service-Auth` / `X-End-User-Id` headers and backend wrappers: see [internal-integration.md](internal-integration.md).

## Endpoints

### `GET /health`

Health check — returns service status and model load state. **No authentication required.** Answers `503` with `"status": "unavailable"` and `"model_loaded": false` when the v2 model files are missing, so an orchestrator keeps the previous container.

```json
{ "status": "ok", "version": "2.0.0", "model_loaded": true }
```

### `POST /api/v2/evaluate`

Evaluate pronunciation quality. **Requires `X-API-Key` header.** Scores come from a phoneme-level model and a learned scorer, with per-word timing.

**Request** (multipart/form-data):

| Field            | Type   | Description                            |
| ---------------- | ------ | -------------------------------------- |
| `audio`          | File   | Audio file (wav, mp3, ogg, flac, webm) |
| `reference_text` | string | Text the speaker should have said      |

> **Upload limit:** Maximum audio file size is **10 MB**. Larger files return HTTP 400.

> **Fastest input:** 16 kHz mono WAV, trimmed to the speech. WAV and FLAC are read in memory; MP3, OGG and WebM go through an ffmpeg subprocess first. Model time grows with clip length: on the 2 vCPU production host about 0.1 s for a 1 s clip, 0.3-0.4 s for 5 s and 2.3-2.4 s for 30 s (p50, 2026-12-06, see [evaluation.md](evaluation.md#latency-and-memory)).

The response keeps the shape of the retired v1 endpoint (removed in 2.0.0) and adds word timing. What each field means:

| Field | Behaviour |
| --- | --- |
| `results.word_details[].start_ms` / `end_ms` | **New.** Word position in the audio (ms). |
| `transcribed_text` | The heard **IPA string**, not words (there is no word ASR). |
| `phoneme_details[].actual_ipa` | The phone the model heard (empty = not heard). |
| `phoneme_details[].is_correct_ipa` | Learned verdict (phone score < 1.48 of 2), **not** `actual_ipa == expected_ipa`. On speechocean762 test, 18% of phones are heard differently yet accepted (accent-neutral variants such as ɪ/i, ʌ/ɑ) and 0.3% are heard correctly yet flagged. Use it for "needs practice"; use `actual_ipa` for "what it sounded like". |
| `phoneme_details[].gop_score` | Phone score on 0-100 (learned score x 50). |
| `overall_score`, `accuracy_score`, `fluency_score`, `prosody_score` | Learned predictions mapped through one stricter curve, `100 x (s/10)^1.4`. Not comparable with the retired v1 scores. |
| `completeness_score` | Share of expected phones that were heard (rule, not learned). |
| `error_type` | `Omission` (no phone of the word heard), `Mispronunciation` (word score < 60), then `UnexpectedBreak` / `MissingBreak` from the aligned word gaps. `Insertion` is never set on words. |

Behaviour worth knowing:

- Audio with no decodable speech (silence, noise, a different sentence; fewer than 20% of the expected phones heard) returns the zero-score response instead of a guess.
- Words that contain no pronounceable phone (for example a lone `'`) are left out of `word_details`; a reference with no pronounceable word returns `400`.
- Audio shorter than 25 ms, or too short to align the reference text, returns `400`.
- If the v2 model files are not on the server the endpoint returns `503`.

Details of the model and scoring: [scoring-v2.md](scoring-v2.md).

<details>
<summary>Example response (real output for the sanity clip "yellow word" scored against "hello world")</summary>

```json
{
  "reference_text": "hello world",
  "transcribed_text": "jɛloʊ wɝd",
  "results": {
    "reference_ipa": "həloʊ wɝld",
    "actual_ipa": "jɛloʊ wɝd",
    "word_details": [
      {
        "word": "hello",
        "expected_ipa": "həloʊ",
        "actual_ipa": "jɛloʊ",
        "phoneme_details": [
          {
            "expected_ipa": "h",
            "actual_ipa": "j",
            "is_correct_ipa": false,
            "confidence_ipa": 0.0,
            "gop_score": 67.56,
            "gop_quality": "good"
          },
          {
            "expected_ipa": "ə",
            "actual_ipa": "ɛ",
            "is_correct_ipa": false,
            "confidence_ipa": 0.0,
            "gop_score": 25.03,
            "gop_quality": "poor"
          },
          {
            "expected_ipa": "l",
            "actual_ipa": "l",
            "is_correct_ipa": true,
            "confidence_ipa": 1.0,
            "gop_score": 93.64,
            "gop_quality": "excellent"
          },
          {
            "expected_ipa": "oʊ",
            "actual_ipa": "oʊ",
            "is_correct_ipa": true,
            "confidence_ipa": 1.0,
            "gop_score": 96.7,
            "gop_quality": "excellent"
          }
        ],
        "ipa_accuracy": 50.0,
        "word_gop_score": 58.92,
        "word_gop_quality": "fair",
        "error_type": "Mispronunciation",
        "start_ms": 160,
        "end_ms": 440
      },
      {
        "word": "world",
        "expected_ipa": "wɝld",
        "actual_ipa": "wɝd",
        "phoneme_details": [
          {
            "expected_ipa": "w",
            "actual_ipa": "w",
            "is_correct_ipa": true,
            "confidence_ipa": 1.0,
            "gop_score": 97.82,
            "gop_quality": "excellent"
          },
          {
            "expected_ipa": "ɝ",
            "actual_ipa": "ɝ",
            "is_correct_ipa": true,
            "confidence_ipa": 1.0,
            "gop_score": 95.1,
            "gop_quality": "excellent"
          },
          {
            "expected_ipa": "l",
            "actual_ipa": "",
            "is_correct_ipa": true,
            "confidence_ipa": 0.0,
            "gop_score": 85.5,
            "gop_quality": "excellent"
          },
          {
            "expected_ipa": "d",
            "actual_ipa": "d",
            "is_correct_ipa": true,
            "confidence_ipa": 1.0,
            "gop_score": 91.06,
            "gop_quality": "excellent"
          }
        ],
        "ipa_accuracy": 100.0,
        "word_gop_score": 91.64,
        "word_gop_quality": "excellent",
        "error_type": "None",
        "start_ms": 560,
        "end_ms": 920
      }
    ],
    "overall_ipa_accuracy": 75.0,
    "overall_gop_score": 81.55,
    "overall_gop_quality": "excellent"
  },
  "accuracy_score": 57.26,
  "completeness_score": 87.5,
  "fluency_score": 74.69,
  "prosody_score": 68.98,
  "overall_score": 55.8,
  "level": "fair",
  "feedback": "Fair pronunciation. Several sounds need practice. Focus on the phonemes marked with low scores. Score: 55.8/100."
}
```

</details>

### `GET /api/v1/text-analysis`

Analyse English text and convert to IPA with per-word phoneme breakdown. **Requires `X-API-Key` header.**

**Query Parameters:**

| Param  | Type   | Description                           |
| ------ | ------ | ------------------------------------- |
| `text` | string | English text to analyse (1–500 chars) |

**Response** (JSON):

```json
{
  "text": "hello world",
  "ipa": "hɛloʊ wɝld",
  "words": [
    {
      "word": "hello",
      "ipa": "hɛloʊ",
      "phonemes": ["h", "ɛ", "l", "oʊ"]
    },
    {
      "word": "world",
      "ipa": "wɝld",
      "phonemes": ["w", "ɝ", "l", "d"]
    }
  ]
}
```

### `GET /api/v1/model-info`

Return service metadata and capabilities. **No authentication required.**

**Response** (JSON):

```json
{
  "app_name": "Pronunciation Validator",
  "app_version": "2.0.0",
  "phone_model": "hubert-phone-ctc/model.int8.onnx",
  "sample_rate": 16000,
  "max_duration_sec": 30,
  "max_upload_mb": 10,
  "supported_formats": [
    "audio/flac",
    "audio/mp3",
    "audio/mpeg",
    "audio/ogg",
    "audio/wav",
    "audio/wave",
    "audio/webm",
    "audio/x-wav"
  ]
}
```

## Errors

| Status | When |
| --- | --- |
| `400` | Empty or oversized upload (> 10 MB), unsupported format, audio too long (> 30 s) or too short, empty reference text, reference without pronounceable words |
| `401` / `403` | Missing / wrong `X-API-Key` |
| `422` | Reference text rejected by validation |
| `429` | Rate limit exceeded (per IP, or per end user in [internal mode](internal-integration.md)) |
| `503` | Inference queue full (`Retry-After`), or model files not available |
| `504` | Request timeout (`REQUEST_TIMEOUT_SEC`) |
| `500` | Unexpected error |

## Example cURL

```bash
# Evaluate pronunciation (requires API key)
curl -X POST http://localhost:8000/api/v2/evaluate \
  -H "X-API-Key: your-secret-api-key-here" \
  -F "audio=@recording.wav" \
  -F "reference_text=hello world"

# Text analysis — IPA conversion (requires API key)
curl "http://localhost:8000/api/v1/text-analysis?text=hello+world" \
  -H "X-API-Key: your-secret-api-key-here"

# Model info (public — no API key)
curl http://localhost:8000/api/v1/model-info

# Health check (public — no API key)
curl http://localhost:8000/health
```
