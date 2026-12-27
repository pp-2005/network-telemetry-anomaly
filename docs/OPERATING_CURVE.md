# Operating curve and bootstrap uncertainty (v0.2 addendum)

## Question

At the locally calibrated operating point, how sensitive is recall to the
threshold — and is the candidate's small pooled recall edge distinguishable
from sampling noise?

## Protocol

- Use the **per-site normal-only local calibration** from [LOCAL_CALIBRATION.md](LOCAL_CALIBRATION.md)
  (Phase 1 reference, frozen forests 54 and 86 features), pooled over the four
  sites (Guangzhou, Nanjing, Shenyang, Xian; 60 Phase 2 incidents).
- Sweep alpha in {5e-4, 1e-3, 2e-3, 5e-3, 1e-2, 2e-2}; threshold = 1 - alpha.
  Alpha 5e-4 / threshold 0.9995 is the pre-specified primary operating point.
  PR-AUC and ROC-AUC do not depend on alpha; only alert decisions change.
- Paired event-level bootstrap: resample the 60 incidents with replacement
  5,000 times (seed 42), computing candidate recall minus primary recall.
  Also report Wilson 95% intervals for each model's recall. This is an
  unstratified pooled-event bootstrap; family-level n is small (firewall 15,
  link 13).
- Reproduce: `python scripts/operating_curve.py` ->
  `reports/operating_curve_multisite_validation.json` and `.csv`.

## Operating curve (pooled, 4 sites, 60 incidents)

| Alpha | Model | Events | Firewall | Link | Routing | FP/day | Min precision | Min recall |
|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 0.0005 | Primary | 22/60 | 5/15 | 0/13 | 0/13 | 2.65 | 0.724 | 0.335 |
| 0.0005 | NetFlow candidate | **24/60** | **6/15** | 0/13 | 1/13 | **2.53** | **0.741** | **0.357** |
| 0.001 | Primary | 23/60 | 5/15 | 0/13 | 1/13 | 4.67 | 0.626 | 0.350 |
| 0.001 | NetFlow candidate | 25/60 | **6/15** | 0/13 | **2/13** | 4.48 | 0.644 | 0.373 |
| 0.002 | Primary | 26/60 | 6/15 | 1/13 | 1/13 | 9.92 | 0.440 | 0.379 |
| 0.002 | NetFlow candidate | **29/60** | **7/15** | 1/13 | **3/13** | 8.38 | **0.499** | **0.396** |
| 0.005 | Primary | 30/60 | 8/15 | 2/13 | 1/13 | 22.52 | 0.257 | 0.440 |
| 0.005 | NetFlow candidate | **33/60** | **9/15** | 2/13 | **3/13** | 19.36 | 0.306 | 0.460 |
| 0.01 | Primary | 37/60 | 10/15 | **4/13** | 4/13 | 34.20 | 0.155 | 0.464 |
| 0.01 | NetFlow candidate | 38/60 | **11/15** | 3/13 | 5/13 | 30.16 | 0.193 | 0.482 |
| 0.02 | Primary | **44/60** | 11/15 | **6/13** | 8/13 | 50.40 | 0.090 | 0.516 |
| 0.02 | NetFlow candidate | 43/60 | 11/15 | 5/13 | 8/13 | 45.15 | 0.116 | 0.520 |

The PR-AUC is constant per model across alpha: primary 0.3868, candidate
0.4165. Raising alpha lowers the threshold: link recall only becomes non-zero
at alpha 0.002 (1/13 for both models) where FP/day is already 8.4-9.9. At
alpha 0.01-0.02 link recall finally reaches 4-6/13 but costs 30-50 false alarms
per day. No point on this curve gives both useful link/firewall recall and an
acceptable false-alarm budget. The candidate is **not uniformly better** at
high alpha either (e.g. link 3/13 vs primary 4/13 at alpha 0.01).

## Bootstrap uncertainty at alpha 5e-4 (normal_only local calibration)

| Family | n | Primary recall (95% Wilson) | Candidate recall (95% Wilson) | Delta (candidate - primary) | Paired bootstrap 95% CI | p(delta <= 0) |
|---|---:|---:|---:|---:|---:|---:|
| All | 60 | 36.7% (25.6-49.3%) | 40.0% (28.6-52.6%) | +3.3 pp | [0.0, +8.3] pp | 0.132 |
| Firewall | 15 | 33.3% | 40.0% | +6.7 pp | [0.0, +20.0] pp | 0.355 |
| Link | 13 | 0% | 0% | 0 | [0, 0] | 1.0 |
| Resource | 19 | 89.5% | 89.5% | 0 | [0, 0] | 1.0 |
| Routing | 13 | 0% | 7.7% | +7.7 pp | [0.0, +23.1] pp | 0.360 |

## Interpretation

- The candidate's point estimate is better on pooled recall (+2 events), PR-AUC,
  precision and FP/day, but the recall edge is **not statistically significant**
  at n=60: the paired bootstrap CI includes zero for overall, firewall and
  routing, and almost all bootstrap mass is on zero delta (the observed +2 is
  entirely two incidents).
- Raising alpha is not a free win: to catch the first link event the system
  needs alpha >= 0.002 (threshold 0.998), producing ~8-10 false alarms/day; useful
  link recall (4-6/13) needs alpha 0.01-0.02 (30-50 FP/day). No threshold reaches
  the pre-specified false-alarm budget while materially closing the link gap.
- **Decision unchanged:** candidate remains preferred v0.3 candidate; primary
  54-feature bundle stays frozen default. Do not claim a statistically confirmed
  NetFlow win. Next: link/firewall-specific features and a genuinely label-free
  contamination-robust calibration (exploratory tries with naive top-trimming,
  parametric tail fits, quantile transfer and role alpha correction did not
  yield a usable calibration and were not promoted to reports).
- **Exploratory site-aggregation check:** replacing max device percentile with
  top-k mean (k=2,3,5,9 per timestamp) was much worse at a matched site-level
  normal calibration (pooled events fell from 17/60 to <=5/60 primary and from
  19/60 to <=5/60 candidate; link stayed 0 in every k). There is no evidence of
  a coordinated multi-device link signature in these scores; max (k=1) remains.
