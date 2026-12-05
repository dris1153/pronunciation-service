<!-- doc-id: docs-scoring-constants | rev: 27d5a197 -->
# Scoring Constants Rationale

Why each hardcoded scoring constant has the value it does. Bumping any of
them requires running the sanity suite:

```
python scripts/sanity_eval.py \
    --api-key=$API_KEY \
    --compare-baseline=tests/sanity_dataset/sanity_baseline.json
```

If the comparator reports a deviation > 5pt or any tier flip, decide:

- **Intentional recalibration?** → update `sanity_baseline.json` and document
  the change here.
- **Regression?** → revert.

---

## 1. Phoneme similarity partial credit: `0.3`

- **Where:** `app/services/phoneme_align.py` — `_phoneme_similarity`.
- **Empirical:** Substituting a phoneme with one in the same phonetic group
  (e.g. ɛ↔æ, both front vowels) gets 0.3 vs 1.0 (match) or 0.0 (different
  group).
- **Used by v2:** an input feature of the phone scorer (`scorer.py`) and the
  `confidence_ipa` field of the response.
- **Risk if changed:** the scorer was trained with 0.3; changing it requires
  retraining `scorer.json` ([training.md](training.md)).

## 2. CTC hop size: `320`

- **Where:** `app/services/scoring_rules.py` — `_HOP_SIZE`.
- **Rationale:** the HuBERT conv front end has a 20 ms stride: 320 samples
  per frame at 16 kHz. Converts aligned word gaps to seconds for the break
  thresholds.
- **Risk if changed:** a phone model with another stride also REQUIRES
  updating this constant; otherwise break detection uses wrong gaps.

The constants of the retired v1 pipeline (GOP floor/ceiling, speed
penalties) were removed with it in 2.0.0; the last code with them is git tag
`v1-final`.

---

## v2 constants (`app/services/v2/`)

Sections 1-2 are shared helpers. The v2 pipeline has its own constants, mostly learned from data:

| Constant | Value | Where | Why |
| --- | --- | --- | --- |
| `SCORE_CURVE_EXPONENT` | `1.4` | `pronunciation_v2_service.py` | Maps the expert-scale predictions (mostly 6-10) onto the stricter scale the retired v1 used: `100 x (s/10)^1.4`. 1.3 left `poor_001` at 59.4, too close to the 60 line. Tuned on 5 synthetic clips; recalibrate on real learner audio. Moves utterance correlations by <= 0.005 |
| `MIN_HEARD_RATIO` | `0.2` | `pronunciation_v2_service.py` | Below 20% of expected phones heard, the audio is treated as no speech (zero score). Lowest share in real speechocean762 speech is 0.31 |
| `mdd_threshold` | `1.48` (of 2) | `scorer.json` | Phone score below this means `is_correct_ipa = false`. Chosen to maximise mispronunciation F1 on out-of-fold train predictions |
| `MIN_SAMPLES` | `400` | `phone_model.py` | The HuBERT conv front-end rejects shorter audio (25 ms) |
| `Z_CLIP` | `10` | `scorer.py` | Rare-phone one-hots have tiny variance; unclipped z-scores reached ~200 and broke the fit |
| Mispronunciation word threshold | `60` | `scoring_rules.py` | Same value as Azure and the retired v1 |
| Break thresholds | `0.8 s` / `0.15 s` | `scoring_rules.py` | Applied to the aligned word spans (same values as the retired v1) |

Changing the phone model, the feature layout or the phone inventory requires retraining `scorer.json` ([training.md](training.md)). Quality is checked with `scripts/speechocean762_eval.py` ([evaluation.md](evaluation.md)).

## How to update a constant safely

1. Make the change in the relevant service file.
2. Restart the local server.
3. Run:
   ```
   python scripts/sanity_eval.py \
       --api-key=$API_KEY \
       --compare-baseline=tests/sanity_dataset/sanity_baseline.json
   ```
4. If exit code 0: change is within tolerance. Commit alongside an entry in
   the changelog below.
5. If exit code 1 with intentional recalibration: regenerate baseline, commit
   both files, document the recalibration here.
6. If exit code 1 with unintended regression: revert.

## Changelog

- _2026-05-04_ — Initial documentation (Phase 06).
