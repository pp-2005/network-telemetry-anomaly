# Topology-aware neighbour-context features (v0.4 addendum)

## Question

Can the link/interface topology make per-device anomaly scores more sensitive,
especially for link, service and routing incidents that local detectors miss?

## Graph and feature construction

- Source: `data/reference/metadata__links.csv`.
- Edges used: devices sharing an **intra-site shared network** (core, mid or
  access). Cross-site transit and eBGP adjacencies were excluded in this first
  experiment. Resulting neighbour map for every site: br-1/br-2 neighbours
  br-other + cr-1 + cr-2; cr-1/cr-2 add fw; fw connects to cr-1/cr-2 and the
  four access devices; traffic-vm and service-vm-1/2/3 connect to each other
  and fw.
- For each of 23 signal features (traffic, drops/errors, BGP/OSPF/routing
  state/counters, CPU/memory/disk/load), compute per-device robust z from that
  site's Phase 1 normal minutes (median/MAD, clipped), take |z| clipped at 20,
  then average over each device's neighbours. These 23
  `ctx_peer_absz_mean__<feature>` columns are appended to the 54 primary
  features (77 features total).
- Evaluation: per-site normal training from scratch for both rows (same
  200-tree Isolation Forest, EMA span 5, alpha 5e-4). This isolates the feature
  effect; no frozen forest is reused for the topology row. 7 sites, 120
  incidents. This is exploratory; no untouched site remains.

Code: `src/ntad/topology.py`, `scripts/evaluate_topology_features.py`.
Reports: `reports/topology_features_validation.json` / `.csv`.

## Results (per-site local training; same folds)

| Site (events) | Base 54: events, PR-AUC, FP min/day | Topology 77: events, PR-AUC, FP min/day |
|---|---|---|
| Guangzhou (19) | 7/19, 0.3703, 5.79 | 6/19, 0.3737, 6.68 |
| Nanjing (11) | 2/11, 0.2442, 6.56 | 3/11, 0.1725, 11.82 |
| Shenyang (16) | 8/16, 0.3475, 10.56 | 8/16, 0.2366, 14.96 |
| Xian (14) | 5/14, 0.5249, 4.41 | 4/14, 0.4000, 4.41 |
| Wuhan (20) | 3/20, 0.1034, 5.35 | 3/20, 0.2177, 0.45 |
| Beida (17) | 3/17, 0.2432, 3.12 | 3/17, 0.2105, 4.46 |
| Shanghai (23) | 7/23, 0.2505, 5.36 | 4/23, 0.2664, 4.17 |
| **All 7 sites (120)** | **35/120, 0.2859, 5.89** | **31/120, 0.2467, 6.73** |

Pooled ROC-AUC 0.721 -> 0.702. Family counts baseline -> topology:
firewall 6->7 /28, link **2->0** /25, resource 24->23 /32, routing 2->1 /17,
service 1->0 /18.

## Findings

1. **No overall improvement.** Topology context lowered events 35 -> 31/120,
   PR-AUC 0.2859 -> 0.2467, and raised FP minutes/day 5.89 -> 6.73. Link and
   service recall did not improve (link 2->0; service 1->0).
2. Site-level effects are inconsistent: Nanjing gained one routing event but
   worsened PR/FP; Wuhan has the same 3 events but much higher PR (0.103 ->
   0.218) and fewer FP minutes (5.35 -> 0.45), with the detected mix changing
   from link/resource/routing to resource-only; Xian and Shanghai detract.
3. Naive mean-neighbour |z| is too blunt: it adds 23 noisy columns, dilutes
   site-local forests, and does not encode directional/temporal propagation.
   It is not promoted. The negative result suggests topology needs
   edge-specific, interface-aligned signals (BGP peer state deltas, paired
   interface errors/drops/latency, lagged neighbour propagation) rather than a
   same-network neighbour average.
4. Frozen primary 54 remains the default; NetFlow candidate remains the
   preferred candidate; calibration/adaptation results are unchanged.

## Reproduce

    $env:PYTHONPATH='src'
    python scripts/evaluate_topology_features.py --sites guangzhou,nanjing,shenyang,xian,wuhan,beida,shanghai --prefix topology_features

## Follow-up: signed peer-relative z (second topology formulation)

After the mean |z| context failed, we replaced it with **signed peer-relative z**:
for each of 23 signals, ctx_peer_rel_z__f = own clipped robust z minus the mean z
of same-network neighbours (same intra-site shared core/mid/access graph and
per-site Phase1-normal centres/scales). Per-site normal training from scratch,
54 base vs 77 peer-relative, 7 sites / 120 incidents (script
scripts/evaluate_topology_relative.py; reports topology_relative_features_validation.*).

| Scope | Base 54 | Peer-relative 77 |
|---|---:|---:|
| Events all 7 | 35/120 | **36/120** |
| Recall | 29.2% | 30.0% |
| PR-AUC | 0.2859 | **0.3124** |
| ROC-AUC | 0.7210 | 0.7088 |
| FP episodes/day | 3.54 | **2.51** |
| FP minutes/day | 5.89 | **4.96** |
| Minute precision | 0.605 | **0.677** |
| Firewall | 6/28 | **8/28** |
| Link | 2/25 | 2/25 |
| Resource | 24/32 | **25/32** |
| Routing | 2/17 | 1/17 |
| Service | 1/18 | **0/18** |

Per-site: Guangzhou 7->7, PR .370->.426, FP-min 5.79->2.67; Nanjing 2->2,
.244->.258, 6.56->5.40; Shenyang 8->8, .348->.327, 10.56->9.53; Xian 5->5,
.525->.539, 4.41->6.17; Wuhan 3->2, .103->.146, 5.35->2.68;
Beida 3->3, .243->.209, 3.12->2.82; **Shanghai 7->9, .250->.339, FP-min
5.36->5.36**, adding firewall 2/4 and link 2/4 but losing its only service
event.

**Assessment:** a modest exploratory positive overall (PR +0.0265, FP-min
-0.93/day, +1 event), not a solution: service 0/18 remains, link is still only
2/25, routing drops 2->1, ROC is slightly lower. No untouched site remains
for confirmation, so this is a v0.4 lead for future pre-registered validation,
not promoted. Frozen 54 primary remains default.

## Follow-up: lagged peer absolute z (t−1) — negative

Replacing current signed relative context with **neighbours' absolute z at the
previous minute** (ctx_peer_absz_lag1__<feature>, 23 more columns to 77) gave
32/120 events, PR .2363, FP-min 7.09/day vs base 35/120, .2859, 5.89; firewall
7/28, link 1/25, resource 23/32, routing 1/17, service 0/18. It worsened
overall; lagged propagation is not captured by a simple one-minute neighbour
mean. Not promoted. Code: scripts/evaluate_lagged_peer.py,
reports/lagged_peer_features_validation.*.

## Follow-up: lagged signed peer-relative z (t−1)

After lagged absolute z failed, tested lagged **signed** peer-relative context:
ctx_peer_relz_lag1__<feature> = own clipped robust z at t minus the mean
clipped z of same-network neighbours at t−1. Same per-site normal training
(54 vs 77 features), 7 sites / 120 events.

| Scope | Base 54 | Lagged signed peer-relative 77 |
|---|---:|---:|
| Events | 35/120 | **36/120** |
| PR-AUC | 0.2859 | **0.3132** |
| ROC-AUC | **0.7210** | 0.7140 |
| FP episodes/day | 3.54 | **2.81** |
| FP minutes/day | 5.89 | **5.53** |
| Minute precision | 0.605 | **0.638** |
| Firewall | 6/28 | **8/28** |
| Link | 2/25 | 2/25 |
| Resource | **24/32** | 23/32 |
| Routing | 2/17 | **3/17** |
| Service | **1/18** | 0/18 |

Per-site: Guangzhou 7→7 (PR .370→.423, FP-min 5.79→3.56), Nanjing 2→3
(.244→.264, 6.56→4.96), Shenyang 8→8 (.348→.358, 10.56→10.41), Xian 5→5
(.525→.538, 4.41→6.32), Wuhan 3→2 (.103→.153, 5.35→3.42), Beida 3→3
(.243→.215, 3.12→4.31), Shanghai 7→8 (.250→.311, 5.36→5.66).

**Verdict:** a modest exploratory positive (same +1 event as same-time signed
peer-relative, PR .3132 vs .3124, but FP-min 5.53 vs 4.96 and ROC .714 vs .709).
It is not a clear improvement over the same-time signed even after adding the lag;
service remains 0/18 and no untouched site remains for confirmation. Keep as a
v0.4 lead only; no promotion. Reports: downloads? no — reports/lagged_peer_relative_features_validation.{json,csv};
script scripts/evaluate_lagged_peer_relative.py.
