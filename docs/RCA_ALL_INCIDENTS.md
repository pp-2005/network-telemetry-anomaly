# Root-cause accuracy over all incidents (v0.4 addendum)

Previously RCA accuracy was reported only among detected events. This report
also reports top-1/top-3 when **every incident is in the denominator**
(undetected incidents count as missed root causes). Source: normal_only local
calibration event tables across all 7 non-Chengdu sites (120 incidents per
model); full table in `reports/rca_all_incidents.csv`.

| Model | Events | Detected | Top-1 all incidents | Top-3 all | Top-1 detected only | Top-3 detected only |
|---|---:|---:|---:|---:|---:|---:|
| Primary 54 | 120 | 33 (27.5%) | **25.0%** | 25.8% | 90.9% | 93.9% |
| NetFlow candidate 86 | 120 | 35 (29.2%) | **25.8%** | 27.5% | 88.6% | 94.3% |

Per-family top-1 over all incidents (candidate): firewall 17.9%, link 4.0%,
resource 78.1%, routing 0%, service 0%. Primary: firewall 17.9%, link 4.0%,
resource 75.0%, routing 0%, service 0%.

**Interpretation:** high RCA among detected events (89-94%) is real but applies
only to the ~29% detected; over all incidents root-cause top-1 is only
25-26%. The bottleneck is detection, not ranking among detected. The candidate
has similar all-incident RCA (+0.8 pp) and slightly better top-3 (+1.7 pp)
while detecting +2 events. No promotion; frozen primary remains default.
Full per-site table: reports/rca_all_incidents.csv.
