# Beida held-out check: pre-registered affine alignment + local recalibration

## Outcome summary

**The pre-registered decision rule is satisfied for the NetFlow candidate.**
On the fresh site Beida Phase 2, the candidate under **affine alignment +
local percentile recalibration** detects **7/17 incidents** with PR-AUC
**0.4396**, ROC-AUC 0.7630, **2.38 FP/day**, minute precision 0.862 / recall
0.372. The pre-registered baseline (frozen candidate + local normal_only
calibration) detects 3/17 with PR-AUC 0.1708 and 2.53 FP/day. More events, a
higher PR-AUC and no FP/day penalty -> **lead replicated on one fresh site**.

This is a positive directional result, not a deployment decision: recall is
still 41%, link 0/4, routing 0/1; one site with 17 incidents; no promotion.

## Pre-registration and data

- Pre-registration written and committed **before** downloading/inspecting
  Beida Phase 2: [PREREGISTRATION_BEIDA.md](PREREGISTRATION_BEIDA.md)
  (commit `7db2dd4`).
- Beida Phase 2: **90,720 device-minutes**, 9 devices, **17 incidents**
  (service 7, link 4, resource 3, firewall 2, routing 1). Phase 1 calibration:
  181,417 device-minutes, 39 incidents (used only to define normal masks;
  Phase 2 labels only for evaluation).
- Models unchanged: frozen 54-feature primary and 86-feature NetFlow candidate
  from Chengdu Phase 1 normal; alpha 5e-4 / threshold 0.9995; EMA span 5.
  No threshold or hyper-parameter tuned on Beida.

## Pre-registered comparison (Phase 2)

| Protocol | Model | Events | PR-AUC | ROC-AUC | FP/day | Minute precision | Minute recall |
|---|---|---:|---:|---:|---:|---:|---:|
| Baseline: frozen + local normal_only | Primary | 3/17 | 0.1308 | 0.5920 | 3.27 | 0.500 | 0.110 |
| Baseline: frozen + local normal_only | NetFlow candidate | 3/17 | 0.1708 | 0.7290 | 2.53 | 0.561 | 0.110 |
| **Treatment: affine + localcal** | Primary | **4/17** | **0.1639** | 0.6879 | 5.35 | 0.422 | 0.128 |
| **Treatment: affine + localcal** | **NetFlow candidate** | **7/17** | **0.4396** | **0.7630** | **2.38** | **0.862** | **0.372** |

### Decision rule check (candidate treatment vs candidate baseline)

| Criterion | Baseline | Treatment | Pass? |
|---|---:|---:|---|
| More incidents detected | 3/17 | **7/17** | yes |
| PR-AUC not lower | 0.1708 | **0.4396** | yes |
| FP/day not more than +1.0 above baseline | 2.53 | **2.38** (-0.15) | yes |

**All three criteria pass.** The candidate also beats the primary under the
same treatment (7/17 vs 4/17 events; PR-AUC 0.4396 vs 0.1639; FP/day 2.38 vs
5.35).

### Per-family (treatment, Beida Phase 2)

| Model | Firewall | Link | Resource | Routing | Service |
|---|---:|---:|---:|---:|---:|
| Primary affine+localcal | 1/2 | 0/4 | 2/3 | 0/1 | 1/7 |
| NetFlow candidate affine+localcal | 1/2 | 0/4 | 2/3 | 0/1 | **4/7** |
| NetFlow candidate baseline normal_only | 1/2 | 0/4 | 2/3 | 0/1 | 0/7 |

The candidate gain is driven by **service incidents (0/7 -> 4/7)**. Link,
routing and most firewall incidents remain missed by both models.

## Secondary outcomes (pre-specified as exploratory, not decision-making)

| Method | Model | Events | PR-AUC | FP/day | Minute precision |
|---|---|---:|---:|---:|---:|
| Affine only | Primary | 2/17 | 0.1646 | 0.00 | 0.872 |
| Affine only | NetFlow candidate | 6/17 | 0.4109 | **0.00** | **0.957** |
| Quantile only | Primary | 4/17 | 0.1496 | 11.74 | 0.227 |
| Quantile only | NetFlow candidate | 7/17 | 0.4125 | 3.71 | 0.780 |
| Quantile + localcal | Primary | 3/17 | 0.1340 | 3.71 | 0.521 |
| Quantile + localcal | NetFlow candidate | **7/17** | 0.4326 | **0.89** | **0.905** |

Affine-only gives the candidate 6/17 with zero FP episodes (precision .957) —
high precision but lower recall. Quantile+localcal gives 7/17 at 0.89 FP/day
and is a close second; it was not the pre-registered primary treatment.

## Zero-shot collapse also occurs on Beida

Both frozen bundles alert on **10,039 / 10,080 minutes (99.6%)** zero-shot:
PR-AUC 0.0264 (~the 3.33% base rate), ROC-AUC 0.374, minute precision 0.0295,
minute recall 0.878, all 17/17 events "detected" only because almost every
minute is alert. The FP-episode/day of 0.15 is again an artifact of continuous
alerts. Local percentile calibration alone reduces alerts but gives only 3/17
events (primary and candidate) — the same pattern as Wuhan.

## Interpretation

1. **Fresh-site replication succeeded under the pre-registered rule.** The
   exploratory affine+localcal lead from the five previous sites is not solely
   a product of selecting the best variant on the old holdouts.
2. **The gap is still large.** Candidate recall is 7/17 (41%); service 4/7,
   link 0/4, routing 0/1. Primary is only 4/17. Candidate still cannot be
   promoted as a general cross-site detector.
3. **Zero-shot transfer is unsafe on Beida too** (99.6% alert minutes), even
   though affine+localcal works better. Target-site calibration remains
   mandatory.
4. **Next step:** pre-register the same primary comparison on the last
   untouched site Shanghai before looking at its Phase 2 results; then decide
   whether to promote the *protocol* (not one frozen model) and address
   link/routing/service gaps.

## Reproduce

```powershell
$env:PYTHONPATH='src'
python scripts/validate_multisite.py --sites beida --prefix beida
python scripts/calibrate_multisite.py --sites beida --prefix beida_calibrated --zeroshot-report reports/beida_validation.json
python scripts/evaluate_feature_adaptation.py --sites beida --methods affine,quantile --prefix feature_adaptation_beida
```

Reports: `reports/beida_validation*`, `reports/beida_calibrated_validation*`,
`reports/feature_adaptation_beida_validation.*`.

## Follow-up: Shanghai confirmatory check

A second pre-registered check on Shanghai did **not** satisfy the rule: candidate affine+localcal 11/23 events, PR 0.4038, FP 2.08/day vs baseline 6/23, 0.2740, 0.60/day (FP +1.48 > allowed +1.0). Beida's positive result is therefore not a general confirmation; see [SHANGHAI_VALIDATION.md](SHANGHAI_VALIDATION.md).
