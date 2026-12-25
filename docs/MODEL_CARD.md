# Model card — Network Telemetry Sentinel v0.2

## Model details
- **Primary detector (frozen from v0.1):** per-device Isolation Forest (200 trees, `max_samples=4096`, random_state=42) on 54 primary numeric features, fitted only on normal minutes from Phase 1. The primary operating point and its metrics are unchanged in v0.2.
- **Experimental NetFlow ablation:** 32 additional device-minute features (8 volume, 16 mix, 8 flow-duration) computed for the four collector routers. The full block is not promoted to primary because external link/firewall recall did not reliably improve (see below and `docs/NETFLOW_ABLATION.md`).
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

- **Firewall recall did not improve** externally (0/2 in every variant).
- **Link recall improved by one event** externally (0/6 -> 1/6, a delay incident) only with the two flow-duration share features (`nf_gt100ms_share`, `nf_gt500ms_share`); Phase 1 also gained one link event (0/11 -> 1/11). The full NetFlow block did not catch any external link/firewall event and reduced overall events to 3/14. This is weak, exploratory evidence; the v0.1 primary model remains the recommended model.

## Known failure modes
- Link delay/loss and firewall policy/rate-limit faults often show no distinctive host/interface/routing deviation within the selected threshold. NetFlow aggregates only partially address link delay: one of six external link incidents becomes detectable with duration shares, while firewall failures remain undetected.
- NetFlow aggregate features can dilute the Isolation Forest signal: adding volume/mix features lowered external event recall from 4/14 to 3/14 and reduced PR-AUC from 0.268 to 0.206.
- Very short incidents (about 1 minute) are easily missed after EMA smoothing.
- Resource faults dominate the experimental triage predictions; external triage accuracy equals the majority-class baseline.
- Small external sample (14 incidents, 4 detected) means RCA 100% has high uncertainty.
- Upstream benchmark quality and licensing have not been independently audited.

## Ethical, privacy, and security notes
- Telemetry here comes from a research testbed benchmark; no production or personal data is processed.
- Do not deploy on real telemetry without privacy review, access control, and change-management approval.
- Explanations should be reviewed by a network engineer before remediation; false alerts can cause alert fatigue.

## Maintenance and reproducibility
- Random seeds fixed; pure Python/scikit-learn/pandas; unit tests run without downloading data.
- Regenerate all metrics with `python -m ntad.pipeline`; output `reports/metrics.json`, `reports/netflow_ablation.csv` and `artifacts/model.joblib`. Use `--rebuild-features` to recompute the NetFlow aggregates from raw CSV.
- Version: 0.2.0 (pipeline); primary detector artifact remains conceptually v0.1. Any retraining with new phases/sites must repeat temporal or spatial holdout evaluation.
