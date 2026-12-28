# Recency-limited Phase 1 reference (v0.4 addendum)

After the unlabelled rolling Phase 2 reference failed, we tested the other
meaning of recent-normal: keep the **Phase 1 labels** but build each device's
percentile reference from only the last K days of Phase 1 normal minutes
(cutoff = Phase1 max timestamp minus K days). Frozen forests, raw features,
fixed alpha 5e-4; 7 sites, 120 incidents. Script:
scripts/evaluate_recent_phase1_reference.py; reports:
reports/recent_phase1_reference_validation.{json,csv}.

## Pooled results (all 7 sites, 120 incidents)

| Reference | Model | Events | PR-AUC | FP minutes/day |
|---|---|---:|---:|---:|
| Full Phase 1 normal_only (14 days) | Primary | 33/120 | 0.2715 | 4.16 |
| Last 1 day | Primary | 46/120 | 0.1943 | 12.32 |
| Last 3 days | Primary | 47/120 | 0.2426 | 13.15 |
| Last 7 days | Primary | 42/120 | 0.2602 | 9.68 |
| Full Phase 1 normal_only (14 days) | Candidate | 35/120 | 0.3097 | 3.65 |
| Last 1 day | Candidate | 54/120 | 0.2472 | 9.54 |
| Last 3 days | Candidate | 54/120 | 0.2942 | 10.78 |
| Last 7 days | Candidate | 46/120 | **0.3175** | 6.88 |

## Per-site highlights (candidate)

- Shanghai last 7 days: 12/23 events (vs 6/23 full), PR .333 vs .274, but
  FP-min 8.04 vs 3.57/day; last 1-3 days reach 15/23 but FP-min 23-24/day.
- Wuhan last 3 days: 7/20 (vs 2/20), PR .284 vs .235, FP-min 6.99 vs 0.30.
- Xian last 7 days: 7/14 (vs 6/14), PR .596 vs .605 (slightly lower), FP-min
  2.94 vs 2.35.
- Shenyang last 7 days candidate: 8/16, PR .351 vs .365, FP-min 4.25 vs 3.52.
- Nanjing/Guangzhou/Beida are in reports/recent_phase1_reference_validation.csv.

## Verdict

Recency-limited Phase 1 reference is **mixed / not a reliable improvement**:
last 7 days candidate gains +11 events and a tiny PR edge (+0.0078) but almost
doubles FP-minutes (3.65 -> 6.88/day); 1-3 days raise FP 2.6-3x and lower PR.
Primary loses PR at every recency setting. The full 14-day Phase 1 normal_only
reference remains the default reference method; no promotion. This closes both
"recent" variants (unlabelled rolling Phase 2 and recency-limited labelled
Phase 1).
