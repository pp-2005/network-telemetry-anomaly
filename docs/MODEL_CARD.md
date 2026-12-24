# Model card — Network Telemetry Sentinel v0.1

## Model details
- **Primary detector:** per-device Isolation Forest (200 trees, `max_samples=4096`, random_state=42) on 54 numeric features, fitted only on normal minutes from Phase 1.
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
- Modalities: node host metrics, interface metrics, routing metrics. NetFlow and service KPIs are not used in v0.1.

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

## Known failure modes
- Link delay/loss and firewall policy/rate-limit faults often show no distinctive host/interface/routing deviation within the selected threshold.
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
- Regenerate all metrics with `python -m ntad.pipeline`; output `reports/metrics.json` and `artifacts/model.joblib`.
- Version: 0.1.0. Any retraining with new phases/sites must repeat temporal or spatial holdout evaluation.