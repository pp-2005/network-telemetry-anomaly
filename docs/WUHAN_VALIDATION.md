# Fifth-site stress test — Wuhan (v0.2 addendum)

## Question

Do the frozen primary and full-NetFlow candidate transfer to a fifth, larger
site that was not among the original four validation sites?

## Data and protocol

- **Site:** Wuhan. Phase 2 holdout 2026-09-17 04:00 -> 2026-09-24 04:00 UTC:
  90,651 device-minutes, **20 labelled incidents** (firewall 7, link 4,
  resource 3, routing 2, service 4).
- **Calibration window:** Wuhan Phase 1, 181,364 device-minutes, 52 labelled
  incidents (used only for local percentile references in the calibration arm).
- Same frozen bundles as before: 54-feature primary and 86-feature full-NetFlow
  candidate, both fitted only on Chengdu Phase 1 normal minutes; same
  alpha = 5e-4 / threshold 0.9995 and EMA span 5.
- Zero-shot: Wuhan device IDs and event roots mapped by role to Chengdu IDs;
  feature values, thresholds and forests unchanged.
- Local calibration: per-site per-device percentile reference rebuilt from
  Wuhan Phase 1 (normal_only excludes Phase 1 incidents + cooldown; label_free
  uses all Phase 1 minutes); Phase 2 untouched.
- Reproduce:
  ```powershell
  $env:PYTHONPATH='src'
  python scripts/validate_multisite.py --sites wuhan --prefix wuhan
  python scripts/calibrate_multisite.py --sites wuhan --prefix wuhan_calibrated --zeroshot-report reports/wuhan_validation.json
  ```
  Reports: `reports/wuhan_validation.*`, `reports/wuhan_calibrated_validation.*`.

## Zero-shot results (frozen models, no local calibration)

| Model | PR-AUC | ROC-AUC | Alert minutes | Minute precision | Minute recall | Events | FP episodes/day | Mean latency |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Primary | 0.0304 | 0.453 | 9,955 / 10,080 (98.8%) | 0.034 | 1.00 | 20/20 | 0.30 | 0.49 min |
| NetFlow candidate | 0.0304 | 0.453 | 9,978 / 10,080 (99.0%) | 0.034 | 1.00 | 20/20 | 1.49 | 0.49 min |

**Both models are in near-always-alert collapse on Wuhan.** Positive-minute base
rate is 333/10,080 = 3.30%, which equals PR-AUC 0.0304: the score carries no
ranking information (ROC 0.453). The 20/20 event recall is meaningless because
alerts cover 98.8-99.0% of all minutes (9,563 / 9,586 false-positive minutes).
The low-looking FP-episodes/day (0.30 / 1.49) is an artifact of near-continuous
alerts forming episodes that overlap event windows; minute precision (0.034) and
alert volume expose the failure.

## After per-site local percentile calibration

| Calibration | Model | PR-AUC | ROC-AUC | Events | Minute precision | Minute recall | FP/day | Alert minutes |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| normal_only | Primary | 0.1406 | 0.5973 | 2/20 | 0.605 | 0.069 | 1.93 | 42 |
| normal_only | NetFlow candidate | **0.2351** | **0.6664** | 2/20 | **0.920** | 0.069 | **0.446** | 29 |
| label_free | Primary | 0.1358 | 0.5973 | 1/20 | 0.500 | 0.045 | 1.93 | - |
| label_free | NetFlow candidate | **0.2558** | - | 1/20 | 0.882 | 0.045 | 0.45 | - |

Under local normal_only calibration, both models detect only 2/20 events
(resource 2/3; firewall 0/7, link 0/4, routing 0/2, service 0/4). Candidate has
lower FP and higher PR-AUC/ROC than primary, but neither is usable. Local
calibration fixes the alert volume, not the discriminative power.

## Interpretation

- The four-site validation result is **not universal**: Wuhan is a fifth-site
  failure for both frozen detectors. The candidate's relative edge (higher PR,
  lower FP after calibration) does not make either model deployable there.
- A likely cause is strong distribution shift between Wuhan and Chengdu
  (traffic scale/mix, routing table size, service incidents). The model was
  trained per device on Chengdu normal minutes only; a per-site unsupervised
  recalibration of the percentile reference cannot recover a useful score
  ranking (PR-AUC 0.14-0.24).
- **Decision unchanged but confidence lowered:** the frozen 54-feature bundle
  remains the deployed default; the NetFlow candidate remains experimental. Do
  not claim cross-site generalization until a genuinely site-adaptive method or
  per-site normal training is validated. Report Wuhan alongside the four-site
  tables rather than omitting failed sites.

## Follow-up: per-site normal training does not fix Wuhan

Retraining fresh 54-feature and 86-feature Isolation Forests on Wuhan's own
Phase 1 normal minutes (same settings and alpha; Phase 2 untouched) gives
primary 3/20 events, PR-AUC 0.1034, FP 4.61/day and candidate 4/20 events,
PR-AUC 0.1486, FP 5.50/day (link 1/4, firewall 1/7, resource 1/3, routing 1/2,
service 0/4 for candidate). It slightly raises recall from 2/20 but ranks badly
and fires too often; a site-local forest is **not** a fix. Details and the
four-site comparison are in [SITE_LOCAL_TRAINING.md](SITE_LOCAL_TRAINING.md).

## Follow-up: feature-level domain shift and alignment

Feature diagnostics (Chengdu Phase 1 normal vs Wuhan Phase 1 normal) show a
broad Wuhan-specific traffic shift: 8/54 primary features have median |shift|
> 1 Chengdu MAD (others: 2/54), led by tx/total/rx bytes (2.1 MAD, KS 0.64),
packet rates (1.8 MAD) and traffic_asymmetry (1.1 MAD). service-vm-1 has a
393 MAD traffic shift and 202× scale; br-2 tx bytes shift +6.3 MAD. Filesystem
is shifted at every site and is not Wuhan-specific. Target-site affine
alignment + local percentile recalibration recovers candidate from 2 to 5/20
events on Wuhan (PR 0.328, FP 1.49/day; four-site candidate 29/60, PR 0.4587,
2.65 FP/day) — exploratory only, still link 0/4 and not promoted. Pure
quantile alignment reaches 7/20 candidate but causes 5.84 FP/day candidate /
21.23 primary on four sites. Full report: [WUHAN_DOMAIN_SHIFT.md](WUHAN_DOMAIN_SHIFT.md).
