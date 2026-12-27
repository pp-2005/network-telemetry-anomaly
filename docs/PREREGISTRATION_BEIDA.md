# Pre-registration: held-out Beida check of affine alignment + local recalibration

- **Written:** 2026-12-28 02:20 Asia/Bangkok (before downloading or inspecting
  Beida Phase 2 data/labels).
- **Motivation:** after seeing five sites (four original + Wuhan), the
  exploratory `affine + localcal` variant looked best on the NetFlow candidate
  (29/60 vs 24/60 events on four sites; 5/20 vs 2/20 Wuhan). That selection was
  post-hoc. Beida was not used in any prior model fitting, calibration or
  selection; it is the first fresh-site check.

## Protocol (fixed before seeing Beida results)

- **Data:** official benchmark Beida Phase 1 (normal reference) and Phase 2
  (holdout). Phase 1 incident windows + 3-minute cooldown are excluded from
  feature-normal and percentile-reference statistics only; Phase 2 labels are
  used only for evaluation.
- **Frozen models:** `artifacts/model.joblib` (54 primary features) and
  `artifacts/model_netflow_candidate.joblib` (86 full-NetFlow features), both
  trained only on Chengdu Phase 1 normal minutes. Threshold alpha = 5e-4 /
  0.9995 fixed; EMA span 5; no hyper-parameter is tuned on Beida.
- **Primary comparison (fixed):**
  - Baseline: frozen candidate + per-device local normal_only percentile
    calibration from Beida Phase 1 (existing `calibrate_multisite` protocol).
  - Treatment: **frozen candidate + affine alignment + localcal**. Affine
    alignment maps each device x feature target Phase 1 normal median/MAD to
    the Chengdu Phase 1 normal reference (clip ±50 target robust units);
    then the per-device score percentile reference is rebuilt from the
    aligned Beida Phase 1 normal scores and the same 0.9995 threshold is used.
  - Also report the primary 54-feature bundle under both protocols.
- **Secondary / exploratory (reported, not used for the primary decision):**
  zero-shot frozen, affine-only, quantile-only, quantile+localcal.
- **Readout:** events detected / total, PR-AUC, ROC-AUC, false alarms per day,
  minute precision/recall, per-family counts (firewall, link, resource,
  routing, service).
- **Decision rule:** treat the lead as replicated only if the candidate under
  affine+localcal detects **more** Beida Phase 2 incidents than the baseline
  candidate, its PR-AUC is not lower, and its FP/day is not more than 1.0/day
  above baseline. Otherwise report it as not supported. No promotion follows
  from this single site regardless.
- **Outputs:** `reports/beida_validation*`,
  `reports/beida_calibrated_validation*`,
  `reports/feature_adaptation_beida_validation*`, `docs/BEIDA_VALIDATION.md`.
