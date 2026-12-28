# Cross-method ensemble check (v0.4 addendum)

Combined the two best exploratory all-7-site candidates at A alpha 5e-4 (no new tuning):
- **candidate_affine_localcal**: frozen NetFlow candidate + affine alignment + local percentile calibration
- **topology_signed_lag_primary**: per-site trained primary with signed lagged peer-relative features (77 features)

Ensemble rules are site-level: OR = alert if either method's calibrated site percentile >= 0.9995; AND = both >= 0.9995. No new threshold tuning. 7 sites, 120 incidents.

| Method | Events | PR-AUC | FP episodes/day | FP min/day | Firewall | Link | Resource | Routing | Service |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| candidate_affine_localcal | 43/120 | 0.3632 | - | 5.09 | 10/28 | 2/25 | 28/32 | 2/17 | 1/18 |
| topology_signed_lag_primary | 36/120 | 0.3132 | - | 5.53 | 8/28 | 2/25 | 23/32 | 3/17 | 0/18 |
| **ensemble OR** | **47/120** | **0.3661** | - | **8.99** | 11/28 | 3/25 | 28/32 | 4/17 | 1/18 |
| ensemble AND | 32/120 | 0.3365 | - | 1.62 | 7/28 | 1/25 | 23/32 | 1/17 | 0/18 |

OR adds +4 incidents over affine (47 vs 43) and lifts service to 1/18, link to 3/25, routing to 4/17, but nearly doubles false-alarm minutes (5.09 -> 8.99/day). AND is conservative (1.62 FP-min/day) but only 32/120 events. Neither improves the precision/recall frontier enough to promote; low service/link recall persists.

**Answer to "is this normal?"** The low scores are real, not a reporting bug: unsupervised per-device isolation forests on the host/interface/routing/NetFlow aggregates miss most link and service faults. The dataset is hard and current features are weak for those families. No method tested has produced operationally acceptable cross-site recall; ensemble does not change that.

Code: scripts/evaluate_ensemble.py; reports: reports/ensemble_validation.json / .csv.
