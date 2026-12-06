<!-- doc-id: docs-evaluation | rev: 7edc3f0c -->
# Evaluation, benchmarks and tests

## Quality against expert scores

[speechocean762](https://www.openslr.org/101/) (CC BY 4.0; Zhang et al., Interspeech 2021): 5000 utterances from 250 non-native speakers (Mandarin L1, half children), scored by 5 experts at phone (0-2), word (0-10) and utterance (0-10) level. Extract it to `data/speechocean762/`. The harness runs the pipeline in-process (no HTTP, no rate limit) and resumes from its JSONL output.

```bash
python scripts/speechocean762_eval.py --out data/so762-v2-test.jsonl --report data/so762-v2-test-report.json
python scripts/speechocean762_v2_signal.py data/so762-v2-test.jsonl     # phone correlation, MDD, confusions, latency
```

It reports Pearson correlation for utterance, word and phone scores, and mispronunciation detection (MDD) precision / recall / F1, for all speakers and for adults (18+) only. "Mispronounced" means an expert phone score below 1.0 (about 4% of phones).

| Test split | v1 adults (retired) | v2 adults | v2 all |
| --- | --- | --- | --- |
| Utterance total / accuracy | 0.619 / 0.669 | 0.852 / 0.829 | 0.779 / 0.749 |
| Utterance fluency / prosodic | 0.630 / 0.108 | 0.876 / 0.853 | 0.817 / 0.796 |
| Word accuracy | 0.020 | 0.643 | 0.591 |
| Phone accuracy | 0.033 | 0.630 | 0.590 |
| MDD F1 | 0.269 | 0.537 | 0.480 |

Notes: v2 numbers use the FP32 model; INT8 is within 0.004 on every metric (completeness, a rule-based score with almost no variance in the labels, moved by 0.010). The score curve changes utterance correlations by 0.005 or less. v1 (removed in 2.0.0, last at git tag `v1-final`) is kept here for comparison only; its largest errors came from ASR gibberish on accented speech, and these numbers can no longer be reproduced from this branch. How v2 works: [scoring-v2.md](scoring-v2.md).

### What this does not tell you

- **Every speaker is Mandarin-L1.** Learners with other first languages make different errors (final consonants, th/dh, consonant clusters, vowel length). No numbers exist yet for any other L1.
- The sanity clips behind the score-curve exponent are five synthetic (gTTS) recordings.
- The scorer was not validated on audio between 20 and 30 s.

### Data plan for more first languages

A survey done for Vietnamese found **no open, commercially usable English corpus with pronunciation scores for that L1**; other first languages have not been surveyed. L2-ARCTIC has 24 speakers across six first languages (four each) but binary phone labels and a non-commercial licence; speechocean762 is Mandarin only. The realistic route is to record and annotate learners with the speechocean762 protocol (3+ raters, phone 0-2 / word / utterance), one first language at a time, starting with roughly 50-100 adult speakers and 500-1000 utterances to validate or recalibrate the scorer for that L1.

## Latency and memory

`debugs/benchmark.py` times the real pipeline in-process. `--cpus N` pins the process to N cores to mimic an N-vCPU host.

```bash
python debugs/benchmark.py --int8 --cpus 4 --concurrency 2
```

Measured on a Windows dev box (28 logical cores), gTTS sanity clips 1.2-4.2 s, p50 in ms. The v1 column is from before its removal in 2.0.0:

| 3.4 s clip | v1 (retired) | v2 FP32 | **v2 INT8** |
| --- | --- | --- | --- |
| 2 vCPU | 610 | 375 | **240** |
| 4 vCPU | 381 | 201 | **125** |

| Concurrent (2 slots, 30 requests) | v1 (retired) | v2 FP32 | **v2 INT8** |
| --- | --- | --- | --- |
| 4 vCPU, p50 / p90 ms | 461 / 891 | 155 / 416 | **93 / 271** |
| 4 vCPU, req/s | 3.9 | 8.2 | **13.2** |
| 2 vCPU, req/s | 2.7 | 4.5 | **7.4** |

| Memory (RSS) | after load | after requests |
| --- | --- | --- |
| v1 (retired) | 796 MB | 970-1090 MB |
| v2 FP32 | 928 MB | 1050-1170 MB |
| v2 INT8 | **430 MB** | 600-660 MB |
| v1 + v2 INT8 in one process (1.x server) | 1030-1120 MB | not measured |
| 2.0.0 server (v2 INT8 only, `python main.py`) | 540 MB | 600 MB after 20 requests |

In v2 the model is essentially the whole cost (INT8, 4 vCPU, 3.4 s clip: ONNX ~120 ms, alignment ~3 ms, scorer ~1 ms). INT8 is the default and the only reasonable choice on small hosts; FP32 is heavier than v1 at load. These are dev-box numbers: re-run the benchmark on the real host before sizing it, because INT8 speed-up depends on CPU instruction support. Every `/evaluate` also logs one `evaluate_timing` record with per-stage milliseconds.

Production host (Coolify, 2 shared vCPU AMD EPYC 9354P, other containers running, 2026-12-06), v2 INT8, server-side ms. The ~1 s row is 13 real client requests from the `evaluate_timing` log; the other rows are the in-process pipeline (WAV in, full decode to score), two runs of 10-20 repeats:

| Clip | p50 | p90 |
| --- | --- | --- |
| ~1 s | 79 | 150 |
| 3-4 s | 214-239 | 256-300 |
| 5 s | 321-380 | 385-844 |
| 15 s | 1037-1095 | 1139-1174 |
| 30 s | 2284-2422 | 2427-3092 |

Time grows about 80 ms per second of audio. The first request after a deploy took 4.4 s (g2p 1.0 s, ONNX 3.1 s, both first-call costs), so the server now scores one second of noise at startup and logs `v2 warm-up inference: N ms`.

## Tests

```bash
pytest tests/ -v
```

About 290 tests: API, auth and rate limiting, audio handling, text/IPA, alignment and scoring rules, the v2 CTC alignment (parity with paths recorded from `torchaudio.forced_align`), features, scorer, a golden-response test that pins the `/api/v2/evaluate` output for seven sanity cases (`tests/fixtures/v2_golden.json`; regenerate with `DEBUG=true python -m tests.test_v2_golden` after an intended scoring change), and a guard that the app never imports torch, torchaudio or transformers. Tests needing the real v2 model files (sanity bands, noise gate) skip themselves when the files are absent. `asyncio_mode = "auto"`.

`tests/sanity_dataset/` holds five synthetic recordings (3 good, 2 poor) with expected score bands; regenerate them with `scripts/generate_sanity_audio.py`.
