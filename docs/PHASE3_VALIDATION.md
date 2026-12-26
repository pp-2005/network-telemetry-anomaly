# Phase 3 confirmatory holdout (Chengdu, v0.2 addendum)

## Question

Do the frozen v0.1 primary detector and the v0.2 NetFlow ablation results hold
on a second, later, previously unseen Chengdu phase? In particular:

1. Was the Phase 2 link gain from flow-duration shares (0/6 -> 1/6) real or a
   one-event fluctuation?
2. Does the full NetFlow block help firewall recall / false alarms on more
   incidents?

## Data and protocol

- Phase 3 Chengdu: 2026-10-01 04:00 -> 2026-10-15 03:59 UTC, 5 archives,
  **181,424 device-minutes**, **43 labelled incidents**:
  resource 17, link 13, firewall 7, routing 6. NetFlow adds **29,720,370**
  five-tuple-minute rows (same four collector routers, same 32 aggregate
  features as v0.2).
- The primary model and threshold are **frozen from v0.1** (bundle
  `artifacts/model.joblib`, 54 features, EMA span 5, alpha 5e-4 / threshold
  0.9995). Phase 3 was not used for fitting, feature selection or threshold
  tuning.
- The NetFlow ablation re-fits the **same eight curated variants** from v0.2 on
  Phase 1 normal minutes only and scores Phase 3 unchanged. No new feature
  block or hyper-parameter was introduced for Phase 3.
- Reproduce with
  `python scripts/validate_holdout.py --train-phase 1 --test-phase 3 --site chengdu`.
  Outputs: `reports/phase3_holdout.json`,
  `reports/phase3_holdout_ablation.csv`; pooled tables come from
  `python scripts/summarize_holdouts.py` -> `reports/pooled_holdout_summary.csv`.

## Phase 3 holdout results

| Variant | Features | PR-AUC | Events | Link | Firewall | Resource | Routing | FP/day | Mean latency (min) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Frozen primary (baseline) | 54 | 0.2985 | 11/43 | 1/13 | 0/7 | 9/17 | 1/6 | 4.23 | 2.70 |
| + volume | 62 | 0.3599 | 13/43 | 1/13 | **1/7** | 9/17 | 2/6 | 1.61 | 2.77 |
| + mix | 70 | 0.3512 | 12/43 | 1/13 | 0/7 | 9/17 | 2/6 | 1.31 | 2.76 |
| + duration shares (2) | 56 | 0.3029 | 11/43 | 1/13 | 0/7 | 9/17 | 1/6 | 3.58 | 2.70 |
| + duration (8) | 62 | 0.3387 | 11/43 | 1/13 | 0/7 | 9/17 | 1/6 | 2.48 | 2.61 |
| + volume + mix | 78 | 0.3815 | 13/43 | 1/13 | 1/7 | 9/17 | 2/6 | 0.80 | 2.61 |
| + all NetFlow (32) | 86 | **0.3941** | **13/43** | 1/13 | **1/7** | 9/17 | **2/6** | **0.44** | 2.53 |
| NetFlow only (router-only IF) | 32 | 0.1281 | 3/43 | 0/13 | 1/7 | 0/17 | 2/6 | 0.00 | 2.34 |

The frozen primary's 11/43 detections had mean latency 2.70 min (median 3.18)
and top-1 RCA 90.9% among detected events; 9/17 resource incidents were caught,
while firewall stayed at 0/7.

### Events added / lost by the full NetFlow block

No Phase 3 detections from the frozen primary were lost. Two were added:

- **Firewall** `groundtruth_1001040000_1015040000_93` (`default_route_error` on
  `chengdu-fw`, 2026-10-05 10:31:13 UTC): detected with latency **1.78 min**,
  top-scoring device `chengdu-cr-1`; top-1 RCA is wrong (label is `fw`), top-3
  is correct for +all NetFlow. This is the **first labelled firewall incident
  detected in any ablation**.
- **Routing** `groundtruth_1001040000_1015040000_143` (`wrong_default_route` on
  `chengdu-fw`, 2026-10-07 06:12:31 UTC): latency **2.48 min**, top device
  `chengdu-cr-1`; top-1 RCA is wrong.

The baseline's one Phase 3 link detection is a `loss` incident
(`groundtruth_1001040000_1015040000_121`, latency 0.22 min, top device
`chengdu-service-vm-2`, root `chengdu-traffic-vm`); every NetFlow variant keeps
it, but none adds another link event on Phase 3. NetFlow-only catches the
firewall event and two routing events (including the new routing one) but no
resource or link events, confirming NetFlow is complementary rather than a
standalone detector.

## Pooled across both unseen holdouts (Phase 2 + Phase 3, 57 incidents)

Distinct windows are simply pooled; FP/day is weighted by normal hours.

| Variant | Features | Events | Link | Firewall | Routing | Resource | FP/day | Minute precision |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Frozen primary (baseline) | 54 | 15/57 | 1/19 | 0/9 | 2/8 | 12/21 | 3.26 | 0.506 |
| + duration shares (2) | 56 | 15/57 | **2/19** | 0/9 | 1/8 | 12/21 | 2.77 | 0.537 |
| + volume | 62 | 16/57 | 1/19 | 1/9 | 2/8 | 12/21 | 1.22 | 0.674 |
| + all NetFlow (32) | 86 | **16/57** | 1/19 | **1/9** | 2/8 | 12/21 | **0.44** | **0.890** |

- Phase 2 alone was mixed for the full NetFlow block: PR-AUC 0.268 -> 0.206 and
  events 4/14 -> 3/14 (one routing event lost), while FP/day fell 1.31 -> 0.44.
- Phase 3 alone is clearly positive for the full block: PR-AUC 0.2985 -> 0.3941,
  events 11/43 -> 13/43 (first firewall + one routing), FP/day 4.23 -> 0.44.
- The Phase 2 duration-share link gain **did not replicate**: Phase 3 has the
  same 11/43 events and 1/13 link with or without the two share features. Across
  both holdouts duration shares add one link event (2/19 vs 1/19) but give up a
  routing detection (1/8 vs 2/8), still catch no firewall incident and have
  much higher false-alarm rate than the full block (2.77 vs 0.44/day).

## Decision and caveats

- The full 32-feature NetFlow block is promoted from "not useful" to **v0.3
  candidate** for prospective multi-site validation. It is **not yet the
  primary**: Phase 2 PR-AUC/event recall regressed, Phase 3 is a single site,
  and the pooled recall gain is one event (firewall 1/9 vs 0/9) even though the
  false-alarm reduction is consistent and large.
- The primary bundle (54 features) stays frozen as the deployed default.
- Follow-up [MULTISITE_VALIDATION.md](MULTISITE_VALIDATION.md): zero-shot
  prediction on four additional unseen sites (60 incidents) confirms the full
  NetFlow candidate's PR-AUC and false-alarm advantage at every site (pooled
  PR-AUC 0.2537 → 0.3587, FP/day 11.54 → 4.11), while pooled events move only
  19 → 20/60 and link recall is 0/13 for both. The candidate remains preferred
  v0.3 candidate, not promoted; per-site calibration is the next step.
- Caveats: Phase 3 follows the Phase 2-informed duration design, so it is a
  confirmatory test for the frozen primary and pre-specified variants, not a
  fully pre-registered test of the NetFlow hypothesis; only Chengdu is covered;
  pooled totals are not adjusted for multiple comparisons or clustering by
  incident; the firewall and routing gains have incorrect top-1 RCA.
