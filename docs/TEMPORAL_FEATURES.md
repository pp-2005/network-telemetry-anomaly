# Temporal-delta context features (v0.4 addendum)

Tried a second non-topology feature augmentation after the failed neighbour
context: per-device **one-minute absolute change of robust z** for 23 traffic /
routing / resource signals (ctx_delta_absz__<feature>). Same per-site normal
training protocol as the base 54 primary (200-tree IF, EMA5, alpha5e-4), 7
sites / 120 incidents. No topology edges are used.

| Scope | Base 54 | Temporal 77 |
|---|---:|---:|
| Events all 7 sites | **35/120** | 27/120 |
| PR-AUC | **0.2859** | 0.2654 |
| ROC-AUC | 0.721 | 0.684 |
| FP minutes/day | 5.89 | **4.18** |
| Firewall | 6/28 | 5/28 |
| Link | **2/25** | 1/25 |
| Resource | 24/32 | 21/32 |
| Routing | **2/17** | 0/17 |
| Service | **1/18** | 0/18 |

Per-site (base -> temporal): Guangzhou 7->4, PR .370->.353; Nanjing 2->2,
PR .244->.253, FP-min 6.56->2.19; Shenyang 8->8, PR .348->.253, FP-min
10.56->6.60; Xian 5->5, PR .525->.512, FP-min 4.41->2.94; Wuhan 3->1, PR
.103->.115; Beida 3->3, PR .243->.196; Shanghai 7->4, PR .251->.239. FP-min
falls at several sites but event recall/PR fall overall; link/routing/service
do not improve.

**Verdict:** negative overall; not promoted. One-minute deltas mostly add noise
and do not expose the missing link/routing/service events. Code:
src/ntad/topology.py (make_delta_context), scripts/evaluate_temporal_features.py;
reports: reports/temporal_features_validation.{json,csv}.
