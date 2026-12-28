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
