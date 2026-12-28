# Detection gap analysis after all 7 non-Chengdu sites

## Corpus

120 incidents across Guangzhou, Nanjing, Shenyang, Xian (60), Wuhan (20),
Beida (17), Shanghai (23): firewall 28, link 25, resource 32, routing 17,
service 18. Service incidents exist only in Wuhan (4), Beida (7) and
Shanghai (7).

## Best static baseline: frozen + local normal_only (alpha 5e-4), all 7 sites

| Model | Events | PR-AUC | FP min/day | Firewall | Link | Resource | Routing | Service |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Primary 54 | 33/120 (27.5%) | 0.2715 | 4.16 | 6/28 | 1/25 | 25/32 | 1/17 | 0/18 |
| NetFlow candidate 86 | 35/120 (29.2%) | 0.3097 | 3.65 | 7/28 | 1/25 | 25/32 | 2/17 | 0/18 |

Resource incidents are the only family detected reliably (25/32). All other
families are near-zero; the candidate's +2 events are one firewall and one
routing incident.

## Per-site local retraining baseline (54 primary, no topology; same folds)

| Sites | Events | PR-AUC | FP min/day | Firewall | Link | Resource | Routing | Service |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| All 7 | 35/120 | 0.2859 | 5.89 | 6/28 | 2/25 | 24/32 | 2/17 | 1/18 |

This baseline has similar total recall but lower PR and higher FP than frozen +
normal_only local calibration.

## Where the recall is missing

- **Service: 0/18 for both frozen baselines.** Service incidents are concentrated
  on the three newest sites where target-site score ranking collapses (Wuhan
  normal_only 2/20; Beida 3/17; Shanghai 6/23 for both models). Host/interface
  counters do not distinguish service incidents well.
- **Link: 1/25 frozen normal_only; 2/25 local retraining.** Link events have
  weak local deviations (previous ablation: NetFlow duration helped 1 Phase 2
  link event but did not replicate on Phase 3). Raising alpha to 0.002 on the
  four original sites still found only 1/13 link events for both models.
- **Routing: 2/17 candidate normal_only (1/17 primary).** Most routing
  incidents have no strong local BGP/OSPF gauge deviation at the fixed threshold;
  lower thresholds recover some at the cost of FP.
- **Firewall: 6-7/28.** Policy/rate-limit faults often show little local signal.
- **Wuhan/Beida/Shanghai:** zero-shot alerts 98.5-99.6% of minutes; local
  normal_only restores alert volume but finds only 2-7 events per site. The
  affine/quantile target-site alignment improved some sites (Beida passed a
  pre-registered rule, Shanghai failed FP budget; mixed) but not enough for
  deployment.

## What was tried and closed

| Direction | Outcome |
|---|---|
| NetFlow aggregates (84 features) | modest PR/FP lift; event recall +1-2; link/service still weak |
| Per-site local percentile calibration | required but still misses link/service; label_free over-corrects |
| Local retraining per site | no better than frozen+local; does not fix Wuhan |
| Affine/quantile feature alignment | mixed fresh-site evidence; no promotion |
| Explicit alert-minute budget calibration | Phase 1 budget not guaranteed on Phase 2 (2.8x over on Shanghai) |
| Rolling recent-normal online calibration | worse PR and ~3x FP minutes |
| Topology mean-neighbour context | worsened overall; link/service recall fell |
| Contamination-robust label-free tail fitting | tried trimming/GPD/GMM/quantile transfer; no usable calibration |

## What is needed next for link/service/routing

1. **Service-level KPIs** (DNS/HTTP latency, error rate, request counts) — the
   benchmark release did not include them; host counters are insufficient.
2. **Interface-aligned topology features** using the metadata interface IDs:
   paired interface error/drop deltas and utilisation alignment across a shared
   network, plus lagged neighbour propagation. The failed first topology test
   used only mean neighbour |z| and was too blunt.
3. **Routing control-plane event features**: BGP peer state transitions, prefix
   withdrawals, OSPF adjacency changes/lag rather than only static gauge levels.
4. **Family-aware metrics/operating points** and a larger site set for enough
   link/service incidents; current n per family is small.

## Status

No promotion. Frozen 54-feature primary remains default; full-NetFlow candidate
is the preferred candidate. All benchmark sites are now tested; no untouched
site remains. Full evidence is in README, MODEL_CARD, ROADMAP and the report
files under docs/ and reports/.
