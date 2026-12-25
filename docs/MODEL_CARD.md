# Model card — Network Telemetry Sentinel v0.2

## Model details
- **Primary detector (frozen from v0.1):** per-device Isolation Forest (200 trees, `max_samples=4096`, random_state=42) on 54 primary numeric features, fitted only on normal minutes from Phase 1. The primary operating point and its metrics are unchanged in v0.2.
- **NetFlow candidate (v0.3, not yet primary):** 32 additional device-minute features (8 volume, 16 mix, 8 flow-duration) computed for the four collector routers. Across two unseen Chengdu phases the full block improves pooled false-alarm rate and detects the first labelled firewall incident, but Phase 2 PR-AUC drops; it awaits prospective multi-site validation (see below, `docs/NETFLOW_ABLATION.md`, and `docs/PHASE3_VALIDATION.md`).
- **Scoring:** raw anomaly score = negative mean path length; causal EMA with span 5 per device; per-device empirical percentile against training-normal scores; site score = max device percentile.
- **Alert rule:** alert when site score ≥ 0.9995 (alpha = 5e-4 per device-minute).
- **Auxiliary outputs:** top deviating signals from robust median/MAD z-scores; top device as root-cause candidate; experimental fault-family classifier and supervised detector kept for research comparison only.

## Intended use
- Research and portfolio demonstration of leakage-safe anomaly detection on network telemetry.
- Offline incident replay, triage support, and a template for adding new telemetry modalities.

## Out-of-scope / not intended
- Autonomous remediation, traffic steering, or paging in production without human review.
- Claims of generalization beyond Chengdu or beyond the tested period.
- Using top deviating signals as causal proof. They are statistical deviations only.

## Training data
- AIOps 2026 Benchmark, Chengdu site, Phase 1: 2026-08-19 04:00 → 2026-09-02 04:00 UTC.
- 181,291 device-minute rows; 175,986 normal rows used for fitting/calibration (34 labelled incidents + 3-minute cooldown excluded).
- Primary modalities: node host metrics, interface metrics, routing metrics. NetFlow aggregates are computed in the v0.2 feature table but used only in the experimental ablation; service KPIs are still not used.

## Evaluation data
- External holdout: Chengdu Phase 2, 2026-09-17 04:00 → 2026-09-24 04:00 UTC; 90,720 device-minutes; 14 incidents (34 training incidents in Phase 1).
- Confirmatory holdout: Chengdu Phase 3, 2026-10-01 04:00 → 2026-10-15 03:59 UTC; 181,424 device-minutes; 43 incidents (resource 17, link 13, firewall 7, routing 6). Scored with the frozen primary bundle and the same pre-specified ablation variants; never used for fitting or selection.

## Metrics at the fixed operating point

| Metric | Phase 1 calibration | Phase 2 external |
|---|---:|---:|
| PR-AUC | 0.161 | 0.268 |
| ROC-AUC | 0.657 | 0.730 |
| Event recall | 6/34 (17.6%) | 4/14 (28.6%) |
| Minute precision / recall | 0.516 / 0.128 | 0.675 / 0.156 |
| False-alarm episodes per day | 2.21 | 1.31 |
| Mean / median latency (min) | 2.97 / 2.60 | 6.10 / 3.32 |
| Top-1 / top-3 RCA among detected | 66.7% / 83.3% | 100% / 100% (n=4) |

External per-family recall: resource 3/4, routing 1/2, link 0/6, firewall 0/2.

### v0.2 NetFlow ablation at the same operating point (`alpha = 5e-4`)

| Variant | n features | Phase 1 PR-AUC / events | External PR-AUC / events | External link | External firewall | External routing | External FP/day |
|---|---:|---|---|---:|---:|---:|---:|
| Primary baseline | 54 | 0.161 / 6/34 | **0.268 / 4/14** | 0/6 | 0/2 | 1/2 | 1.31 |
| + duration shares (2) | 56 | 0.177 / 7/34 | 0.279 / 4/14 | **1/6** | 0/2 | 0/2 | 1.17 |
| + all NetFlow (32) | 86 | 0.181 / 9/34 | 0.206 / 3/14 | 0/6 | 0/2 | 0/2 | 0.44 |

- **On Phase 2, firewall recall did not improve** (0/2 in every variant).
- **On Phase 2, link recall improved by one event** (0/6 -> 1/6, a delay incident) only with the two flow-duration share features (`nf_gt100ms_share`, `nf_gt500ms_share`); Phase 1 also gained one link event (0/11 -> 1/11). The full NetFlow block caught no Phase 2 link/firewall event and reduced Phase 2 events to 3/14. The duration gain did not replicate on Phase 3, so the v0.1 primary model remains the deployed default pending multi-site validation of the full block.

### Phase 3 confirmatory holdout (v0.2 addendum)

| Variant | n features | Phase 3 PR-AUC / events | Phase 3 link / firewall / routing | Phase 3 FP/day |
|---|---:|---|---|---:|
| Frozen primary (baseline) | 54 | 0.2985 / 11/43 | 1/13, 0/7, 1/6 | 4.23 |
| + duration shares (2) | 56 | 0.3029 / 11/43 | 1/13, 0/7, 1/6 | 3.58 |
| + volume (8) | 62 | 0.3599 / 13/43 | 1/13, 1/7, 2/6 | 1.61 |
| + all NetFlow (32) | 86 | **0.3941 / 13/43** | 1/13, **1/7**, 2/6 | **0.44** |

Pooled over Phase 2 + Phase 3 (57 incidents): frozen primary 15/57 events, link 1/19, firewall 0/9, routing 2/8, FP/day 3.26, minute precision 0.506; full NetFlow block **16/57**, link 1/19, firewall **1/9**, routing 2/8, FP/day **0.44**, minute precision **0.890**. The full block added the first detected firewall incident on Phase 3 (`default_route_error`, latency 1.78 min, top device `chengdu-cr-1`, root `chengdu-fw`; top-1 RCA wrong) and a routing incident, with no Phase 3 losses. The Phase 2 duration-share link gain did not replicate on Phase 3 (same 11/43 events, link 1/13 either way).

## Known failure modes
- Link delay/loss and firewall policy/rate-limit faults often show no distinctive host/interface/routing deviation within the selected threshold. NetFlow aggregates only partially address this: pooled link recall is 1/19 either way; the full block raises pooled firewall recall only to 1/9, and the Phase 2 duration-share link gain did not replicate on Phase 3.
- NetFlow aggregate features can change Isolation Forest ranking in both directions: on Phase 2 the full block lowered events 4/14 -> 3/14 and PR-AUC 0.268 -> 0.206; on Phase 3 it raised events 11/43 -> 13/43 and PR-AUC 0.2985 -> 0.3941 while cutting FP/day 4.23 -> 0.44.
- Very short incidents (about 1 minute) are easily missed after EMA smoothing.
- Resource faults dominate the experimental triage predictions; external triage accuracy equals the majority-class baseline.
- Small external samples (Phase 2: 14 incidents, 4 detected; Phase 3: 43 incidents, 11 baseline / 13 NetFlow detected) mean per-family and RCA estimates have high uncertainty.
- Upstream benchmark quality and licensing have not been independently audited.

## Ethical, privacy, and security notes
- Telemetry here comes from a research testbed benchmark; no production or personal data is processed.
- Do not deploy on real telemetry without privacy review, access control, and change-management approval.
- Explanations should be reviewed by a network engineer before remediation; false alerts can cause alert fatigue.

## Maintenance and reproducibility
- Random seeds fixed; pure Python/scikit-learn/pandas; unit tests run without downloading data.
- Regenerate all metrics with `python -m ntad.pipeline`; output `reports/metrics.json`, `reports/netflow_ablation.csv` and `artifacts/model.joblib`. Re-run the frozen holdout check with `python scripts/validate_holdout.py --train-phase 1 --test-phase 3 --site chengdu` (outputs `reports/phase3_holdout.json` and `reports/phase3_holdout_ablation.csv`). Use `--rebuild-features` to recompute the NetFlow aggregates from raw CSV.
- Version: 0.2.0 (pipeline); primary detector artifact remains conceptually v0.1. Any retraining with new phases/sites must repeat temporal or spatial holdout evaluation.
