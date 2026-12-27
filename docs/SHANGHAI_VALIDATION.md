# Shanghai held-out check: pre-registered affine alignment + local recalibration

## Outcome summary

**The pre-registered decision rule was NOT satisfied for the NetFlow candidate
on Shanghai.** The treatment improved recall and ranking (6/23 -> 11/23,
PR-AUC 0.2740 -> 0.4038) but its false-alarm rate rose from 0.60 to 2.08/day
(+1.48), exceeding the pre-registered allowance of +1.0/day. The lead is
therefore **not confirmed on Shanghai**, despite the positive Beida check.
Across the two fresh sites the evidence is mixed: Beida passed the rule;
Shanghai failed the FP-budget criterion.

## Pre-registration and data

- [PREREGISTRATION_SHANGHAI.md](PREREGISTRATION_SHANGHAI.md) was committed
  **before** downloading or inspecting Shanghai Phase 2 (commit b5f3a90).
- Shanghai Phase 2: **90,720 device-minutes**, 9 devices, **23 incidents**
  (resource 7, service 7, firewall 4, link 4, routing 1). Phase 1 calibration:
  181,336 device-minutes, 48 incidents (normal masks only; Phase 2 labels only
  for evaluation).
- Same frozen primary 54-feature and NetFlow candidate 86-feature forests from
  Chengdu Phase 1 normal; alpha 5e-4 / 0.9995; no hyper-parameter tuned on
  Shanghai.

## Zero-shot collapse again

Both frozen models alert on almost every minute: primary **9,931/10,080
(98.5%)**, candidate **9,970/10,080 (98.9%)**. PR-AUC 0.0346 (~3.4% positive
base rate), ROC-AUC 0.508, minute precision 0.035/0.034, minute recall 1.0.
The apparent 23/23 event recall is meaningless; FP-day 0.30/1.49 is an artifact
of continuous alert episodes. Target-site calibration is again mandatory.

## Pre-registered comparison (Shanghai Phase 2)

| Protocol | Model | Events | PR-AUC | ROC-AUC | FP/day | Minute precision | Minute recall |
|---|---|---:|---:|---:|---:|---:|---:|
| Baseline: frozen + local normal_only | Primary | 6/23 | 0.2345 | 0.7424 | 0.60 | 0.631 | 0.120 |
| Baseline: frozen + local normal_only | NetFlow candidate | 6/23 | 0.2740 | 0.8043 | 0.60 | 0.631 | 0.120 |
| Treatment: affine + localcal | Primary | 9/23 | 0.3932 | 0.7734 | 1.64 | 0.725 | 0.355 |
| Treatment: affine + localcal | NetFlow candidate | **11/23** | **0.4038** | 0.7972 | **2.08** | 0.585 | 0.393 |

### Decision-rule check (candidate treatment vs candidate baseline)

| Criterion | Baseline | Treatment | Pass? |
|---|---:|---:|---|
| More incidents detected | 6/23 | **11/23 (+5)** | yes |
| PR-AUC not lower | 0.2740 | **0.4038** | yes |
| FP/day not more than baseline + 1.0 | 0.60 | **2.08 (+1.48)** | **no** |

**Result: not supported** under the pre-registered rule (2 of 3 criteria pass).
Do not relax the threshold after seeing the result; report as failed
confirmation.

### Per-family (Shanghai Phase 2)

| Model / protocol | Firewall | Link | Resource | Routing | Service |
|---|---:|---:|---:|---:|---:|
| Primary normal_only baseline | 0/4 | 1/4 | 4/7 | 1/1 | 0/7 |
| Candidate normal_only baseline | 0/4 | 1/4 | 4/7 | 1/1 | 0/7 |
| Primary affine+localcal | 2/4 | 2/4 | 4/7 | 1/1 | 0/7 |
| Candidate affine+localcal | 2/4 | 2/4 | 4/7 | 1/1 | 2/7 |

The treatment recovers firewall and link events (both 2/4) and two service
events for the candidate, but not all seven service incidents.

## Secondary outcomes (pre-specified as exploratory only)

| Method | Model | Events | PR-AUC | ROC-AUC | FP/day | Minute precision |
|---|---|---:|---:|---:|---:|---:|
| Affine only | Primary | 4/23 | 0.3462 | 0.7514 | 0.30 | 0.697 |
| Affine only | Candidate | 6/23 | 0.3174 | 0.7907 | 1.19 | 0.382 |
| Quantile only | Primary | 8/23 | 0.3650 | 0.8646 | 2.23 | 0.695 |
| Quantile only | Candidate | 11/23 | 0.3791 | 0.8825 | 4.17 | 0.420 |
| Quantile + localcal | Primary | 10/23 | 0.3844 | 0.8664 | 1.34 | 0.700 |
| Quantile + localcal | Candidate | **11/23** | **0.4585** | **0.9021** | **1.34** | **0.722** |

Quantile+localcal candidate has the highest PR-AUC and FP 1.34/day (baseline
+0.74, within the old allowance), but it was a secondary variant and changing
the primary treatment after seeing the result would be post-hoc. It is a
hypothesis for a future pre-registered study, not a reversal of the outcome.

## Interpretation

- **Fresh-site evidence is mixed.** Beida met the rule for affine+localcal
  (candidate 7/17 vs 3/17; FP 2.38 vs 2.53). Shanghai does not (candidate
  11/23 vs 6/23 but FP 2.08 vs 0.60, +1.48 > +1.0).
- On both fresh sites the treatment improved recall/PR over baseline, so the
  direction is real enough to continue studying; but **false-alarm control is
  not consistently within the pre-specified budget**.
- No untouched benchmark site remains after Shanghai. Any further tuning must
  avoid self-confirming on these holdouts; pre-register a different validation
  design (e.g., site-level cross-validation with budgeted threshold selection)
  before choosing between affine+localcal and quantile+localcal.
- **No promotion.** Frozen 54-feature primary remains default; NetFlow candidate
  remains preferred candidate. Baseline zero-shot transfer remains unsafe on
  every test site. Link/service coverage improved under adaptation on Shanghai
  but remains far from complete.

## Reproduce

    $env:PYTHONPATH='src'
    python scripts/validate_multisite.py --sites shanghai --prefix shanghai
    python scripts/calibrate_multisite.py --sites shanghai --prefix shanghai_calibrated --zeroshot-report reports/shanghai_validation.json
    python scripts/evaluate_feature_adaptation.py --sites shanghai --methods affine,quantile --prefix feature_adaptation_shanghai

Reports: reports/shanghai_validation*, reports/shanghai_calibrated_validation*,
reports/feature_adaptation_shanghai_validation.*.
