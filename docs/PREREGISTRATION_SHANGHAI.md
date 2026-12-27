# Pre-registration: held-out Shanghai confirmatory check of affine alignment + local recalibration

- **Written:** 2026-12-28 03:59 Asia/Bangkok, **before downloading or inspecting
  Shanghai Phase 2 data or labels**. Shanghai is the last untouched benchmark
  site after the Beida fresh-site check.
- **Motivation:** the exploratory `affine + localcal` candidate lead from the
  five development sites passed a pre-registered decision rule on Beida
  (candidate 7/17 vs baseline 3/17; PR 0.4396 vs 0.1708; FP/day 2.38 vs 2.53).
  This is the confirmatory replication on an independent site.

## Protocol (fixed before seeing Shanghai results)

- **Data:** Shanghai Phase 1 normal reference and Phase 2 holdout. Phase 1
  incident windows + 3-min cooldown are excluded from normal-reference
  statistics only; Phase 2 labels are only for evaluation.
- **Models:** the same frozen primary (54 features) and NetFlow candidate
  (86 features) bundles from Chengdu Phase 1 normal; alpha 5e-4 / threshold
  0.9995, EMA span 5. No parameter is tuned on Shanghai.
- **Primary comparison (fixed):** frozen **NetFlow candidate** under
  - Baseline: per-device local normal_only percentile calibration from
    Shanghai Phase 1 (existing `calibrate_multisite` protocol);
  - Treatment: **affine alignment + localcal** — map each device x feature
    target Phase 1 normal median/MAD to the Chengdu Phase 1 normal reference
    (clip +/-50 target robust units), then rebuild the per-device percentile
    reference from the aligned Shanghai Phase 1 normal scores with the same
    0.9995 threshold.
  Report the primary 54-feature bundle under both protocols as well.
- **Secondary (reported, not decision-making):** zero-shot frozen; affine-only;
  quantile-only; quantile+localcal.
- **Readout:** events detected / total, PR-AUC, ROC-AUC, false alarms/day,
  minute precision/recall, and per-family counts (firewall, link, resource,
  routing, service).
- **Decision rule (same as Beida):** lead is supported only if candidate
  affine+localcal detects **more** Phase 2 incidents than baseline candidate,
  its PR-AUC is not lower, and its FP/day is not more than 1.0/day above
  baseline. Otherwise it is not supported. Even if supported, this is a
  candidate protocol / requires further validation before deployment.
- **Outputs:** `reports/shanghai_validation*`,
  `reports/shanghai_calibrated_validation*`,
  `reports/feature_adaptation_shanghai_validation*`,
  `docs/SHANGHAI_VALIDATION.md`.
