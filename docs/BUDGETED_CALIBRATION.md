# Explicit false-alarm-budget calibration (v0.4 addendum)

## Motivation

A fixed per-device alpha (0.9995) produces widely different site-level false
alarm rates: candidate normal_only baseline ranged from 0.45/day (Wuhan) to
5.54/day (Nanjing), and Shanghai failed the pre-registered rule because the
affine+localcal treatment raised FP/day from 0.60 to 2.08. Can a threshold
chosen from Phase 1 normal minutes to meet an explicit false-alarm budget fix
that?

## Protocol

For each site, model and method, the site score is the maximum device
percentile. We compute its distribution on Phase 1 **normal** minutes
(incident windows + cooldown excluded) and choose the lowest threshold whose
expected site-level false-alarm rate is at most the budget:
**alert-minutes per day** = fraction of normal minutes with site score >=
threshold times 1440. The threshold is then applied unchanged to Phase 2. No
Phase 2 labels are used for threshold selection.

Methods: baseline normal_only percentile calibration (raw feature space);
affine_localcal; quantile_localcal. Models: frozen primary 54 and NetFlow
candidate 86. Sites: all 7 non-Chengdu sites (120 incidents total). Budgets:
**5 and 15 alert-minutes/day**.

An earlier implementation used **episode count per day** as the budget; it was
killed before collecting results because a near-continuous alert stream
collapses to one episode per day and would trivially "meet" any budget. The
reported protocol uses alert minutes/day, which does not have that failure.

This is exploratory: all sites were already used for method selection and no
untouched site remains.

## Pooled results (7 sites, 120 incidents)

| Budget | Method | Model | Events | Recall | PR-AUC | FP min/day | FP episodes/day | Min precision |
|---:|---|---|---:|---:|---:|---:|---:|---:|
| 5/day | baseline normal_only | Primary | 33/120 | 27.5% | 0.2715 | 4.22 | 2.36 | 0.677 |
| 5/day | affine+localcal | Primary | 44/120 | 36.7% | 0.3386 | 7.26 | 3.67 | 0.641 |
| 5/day | quantile+localcal | Primary | 41/120 | 34.2% | 0.2761 | 6.92 | 3.84 | 0.609 |
| 5/day | baseline normal_only | Candidate | 35/120 | 29.2% | 0.3097 | **3.57** | 1.90 | 0.722 |
| 5/day | affine+localcal | Candidate | **52/120** | **43.3%** | **0.4273** | 6.06 | 2.19 | 0.722 |
| 5/day | quantile+localcal | Candidate | 50/120 | 41.7% | 0.3979 | 5.97 | 2.47 | 0.693 |
| 15/day | baseline normal_only | Primary | 40/120 | 33.3% | 0.2715 | 14.43 | 8.27 | 0.415 |
| 15/day | affine+localcal | Primary | 49/120 | 40.8% | 0.3386 | 24.77 | 13.61 | 0.369 |
| 15/day | quantile+localcal | Primary | 55/120 | 45.8% | 0.2761 | 43.36 | 15.19 | 0.240 |
| 15/day | baseline normal_only | Candidate | 45/120 | 37.5% | 0.3097 | **11.06** | 6.39 | 0.499 |
| 15/day | affine+localcal | Candidate | 55/120 | 45.8% | **0.4273** | 18.78 | 8.06 | 0.479 |
| 15/day | quantile+localcal | Candidate | 59/120 | 49.2% | 0.3979 | 20.34 | 8.88 | 0.448 |

## Candidate, 5-minutes/day budget — per-site detail

Each cell is events detected / total (actual Phase 2 false-alarm minutes/day).

| Site | Baseline normal_only | Affine+localcal | Quantile+localcal |
|---|---|---|---|
| Guangzhou (19) | 8/19 (2.08) | 8/19 (3.41) | 8/19 (5.79) |
| Nanjing (11) | 2/11 (9.34) | 4/11 (5.69) | 2/11 (8.17) |
| Shenyang (16) | 8/16 (2.49) | 8/16 (4.99) | 8/16 (6.31) |
| Xian (14) | 6/14 (3.38) | 9/14 (7.35) | 9/14 (10.14) |
| Wuhan (20) | 2/20 (0.30) | 5/20 (4.46) | 5/20 (1.19) |
| Beida (17) | 3/17 (3.71) | **7/17 (2.97)** | 7/17 (3.42) |
| Shanghai (23) | 6/23 (3.57) | 11/23 (**13.55**) | 11/23 (6.70) |

At 5 min/day target the Phase 1-calibrated thresholds were ~0.99954-0.99964
for most candidate rows. Actual Phase 2 false-alarm minutes/day still vary
widely: e.g. Shanghai affine 13.55/day against a calibrated expectation of
4.78/day (2.8x), Xian affine 7.35 vs 4.98; Nanjing baseline 9.34 vs 4.70.
The target is **not enforced** on Phase 2.

## Findings

1. **A budget objective is cleaner than a fixed alpha, but it does not
   guarantee the budget out-of-time.** At 5/day budget the candidate affine
   method reaches **52/120 events, PR 0.4273, precision 0.722** vs baseline
   **35/120, PR 0.3097, 0.722**, with FP episodes/day 2.19 vs 1.90 — but actual
   normal alert minutes/day rise from 3.57 to **6.06** (above the 5 target).
   Pooled Phase 2 false alarms are 1.2x the calibration expectation; one site
   (Shanghai affine) is 2.8x.
2. **It does not rescue the Shanghai pre-registered failure.** At budget 5/day,
   Shanghai affine+localcal is still 11/23 events with **13.55 alert-min/day**
   (vs baseline 6/23, 3.57/day). The threshold .999585 is essentially the old
   .9995; the budget was set on Phase 1 normal and did not anticipate Phase 2
   drift. Quantile+localcal is closer at 6.70/day, still above 5.
3. **Beida remains the positive case** at budget 5: candidate affine 7/17
   (2.97 alert-min/day, within target) vs baseline 3/17 (3.71).
4. At 15/day budget, candidate affine reaches 55/120 and quantile 59/120, but
   actual FP minutes/day are 18.78 and 20.34 vs the 15 target (baseline 11.06).
   Raising the budget buys recall but does not restore calibration validity.
5. **No promotion.** The frozen 54-feature primary remains default; NetFlow
   candidate remains preferred candidate; affine/quantile adaptation stays an
   unconfirmed research lead. A threshold calibrated on Phase 1 normal cannot
   guarantee a Phase 2 budget under the observed temporal/site shift; this is
   a distribution-shift/coverage problem, not solved by changing alpha alone.

## Reproduce and files

    $env:PYTHONPATH='src'
    python scripts/evaluate_budgeted_calibration.py --sites guangzhou,nanjing,shenyang,xian,wuhan,beida,shanghai --budgets 5.0,15.0 --prefix budgeted_calibration

Reports: reports/budgeted_calibration_validation.json and .csv.
Code: scripts/evaluate_budgeted_calibration.py. Runtime ~1080 s for 7 sites.
