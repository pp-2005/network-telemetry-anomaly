# Wuhan domain-shift diagnosis and feature adaptation (v0.3 addendum)

## Question

Why do frozen Chengdu models fail on Wuhan — which feature distributions/scales
differ, and can target-site feature alignment make the frozen forests usable
without using Phase 2 labels?

## Feature-shift diagnosis

Protocol: compare **Chengdu Phase 1 normal** (training reference) with **Wuhan
Phase 1 normal** (incident windows + 3-min cooldown excluded) for every
device × feature. Shift = (Wuhan median - Chengdu median) / Chengdu robust
scale (1.4826 × MAD, std fallback); KS = two-sample empirical KS statistic;
MAD ratio = Wuhan robust scale / Chengdu robust scale. Device IDs are mapped
by role to Chengdu names. No Phase 2 data or labels were used.

Reproduce: `python scripts/diagnose_domain_shift.py --site wuhan --compare-sites guangzhou,nanjing,shenyang,xian,wuhan`.
Outputs: `reports/domain_shift_wuhan_features.csv`,
`reports/domain_shift_wuhan_summary.csv`, `reports/domain_shift_wuhan.json`,
`reports/domain_shift_site_comparison.csv`.

### Headline: the shift is much broader than a threshold problem

- Wuhan has **8/54 primary features with median |shift| > 1 Chengdu MAD**;
  each of Guangzhou/Nanjing/Shenyang/Xian has only 2/54. Wuhan has 11/54 with
  median KS > 0.30 vs 2-4/54 at the other sites. The 8 shifted features are
  exactly the traffic block plus CPU/memory.
- The seven traffic-rate features are the clearest Wuhan-specific shift:
  median |shift| 1.1-2.1 MAD, median KS 0.51-0.64 across 9 devices, and 6-8
  devices have |shift| > 1.

### Top shifted primary features (Wuhan Phase 1 normal vs Chengdu Phase 1 normal)

| Feature | Median abs shift (MAD) | Median shift | Median KS | Max abs shift | Devices >1 MAD |
|---|---:|---:|---:|---:|---:|
| filesystem_used_ratio | 9.40 | +0.07 | 1.00 | 375.77 | 6 |
| tx_bytes_rate | 2.14 | +2.14 | 0.64 | 393.33 | 8 |
| total_bytes_rate | 2.13 | +2.13 | 0.64 | 397.45 | 6 |
| rx_bytes_rate | 2.12 | +2.12 | 0.64 | 227.51 | 6 |
| tx_packets_rate | 1.80 | +1.80 | 0.52 | 308.92 | 6 |
| total_packet_rate | 1.79 | +1.79 | 0.52 | 310.27 | 6 |
| rx_packets_rate | 1.78 | +1.78 | 0.51 | 155.47 | 6 |
| traffic_asymmetry | 1.10 | -1.10 | 0.57 | 75.55 | 6 |
| memory_available_ratio | 0.87 | +0.02 | 0.34 | 7.33 | 4 |
| cpu_usage | 0.84 | +0.11 | 0.41 | 2.56 | 4 |

**Caution:** `filesystem_used_ratio` has a huge shift at **every** site
(median abs shift 8.7-10.6 MAD, median KS 1.0) — a dataset-wide static-level
artifact, not a Wuhan-specific explanation. Memory is also shifted at the
other sites (median abs shift 2.3-3.6). The traffic-rate block is what
distinguishes Wuhan (other sites: 0.3-0.9 MAD, KS 0.14-0.34).

### Device-level detail (traffic shift is dominated by a few devices)

| Device | tx_bytes_rate shift (MAD) | MAD ratio | KS | total_bytes_rate shift | CPU shift | Memory ratio shift |
|---|---:|---:|---:|---:|---:|---:|
| br-1 | +3.86 | 1.85× | 0.79 | +3.72 | -1.57 | -0.34 |
| br-2 | +6.32 | 2.51× | 0.91 | +6.22 | +2.47 | -1.45 |
| cr-1 | +2.36 | 1.37× | 0.66 | +2.48 | -2.56 | +0.02 |
| cr-2 | +1.92 | 1.18× | 0.61 | +2.01 | +2.19 | +0.49 |
| fw | +2.14 | 1.25× | 0.64 | +2.13 | -0.06 | +1.77 |
| service-vm-1 | **+393.33** | **202.2×** | 0.99 | **+397.45** | +0.84 | **-7.33** |
| service-vm-2 | +1.34 | 0.95× | 0.53 | +0.65 | +0.13 | -4.21 |
| service-vm-3 | -1.03 | 1.49× | 0.36 | -0.66 | +0.11 | +0.87 |
| traffic-vm | -0.24 | 0.97× | 0.10 | -0.12 | +0.00 | +0.36 |

- `service-vm-1` is an extreme scale outlier: its traffic median is ~393
  Chengdu MADs above Chengdu's, its MAD is ~202× larger, and 97% of its
  values lie outside Chengdu normal's 0.1-99.9% range. This alone makes a
  frozen Chengdu forest see abnormal traffic as "normal new baseline".
- Border routers also move materially (br-2 +6.3 MAD, ~2.5× scale).
- CPU changes in opposite directions on routers (br-2/cr-2 up ~2.2-2.5 MAD;
  br-1/cr-1 down ~1.6-2.6 MAD), so it is not a uniform site offset.

### Candidate NetFlow extras (32 features)

Device-median shift is 0 for most extras because only border devices carry
non-zero NetFlow aggregates (median across 9 devices hides them). Per-device
max shifts are large on br-1/br-2:

| Feature | Max abs shift (MAD) | Devices >1 MAD |
|---|---:|---:|
| nf_ens4_bytes_share | 60.82 (br-1; KS 0.96, 24.7× scale) | 2 |
| nf_ens4_rows_share | 48.12 | 2 |
| nf_log_dport179_bytes | 13.10 | 2 |
| nf_log_dur_max_ms | 6.12 | 2 |
| nf_dport8080_bytes_share | 3.89 | 4 |
| nf_gt100ms_share | 3.60 | 1 |
| nf_log_bytes | 2.57 | 4 |

So the 32 NetFlow extras are not uniformly shifted; the interface-share and
volume features on border routers are the notable domain differences.

## What was tried: target-site feature alignment

All methods keep the **Chengdu forests frozen** and fit only on target Phase 1
normal minutes (no Phase 2 labels):

1. **AffineAlignment** — per device × feature, map the target normal median/MAD
   to the Chengdu normal median/MAD: `x' = c_ref + clip((x - w_median)/w_scale, -50, 50) * s_ref`.
2. **QuantileAlignment** — map each target value's empirical rank in its
   target Phase 1 normal marginal to the Chengdu normal quantile (saturates at
   reference min/max).
3. **+localcal** — after alignment, rebuild the per-device score percentile
   reference from the target's **aligned Phase 1 normal** scores
   (normal_only) and threshold at alpha 5e-4, still scoring with frozen forests.

Code: `src/ntad/adaptation.py`, `scripts/evaluate_feature_adaptation.py`.
Outputs: `reports/feature_adaptation_validation.json` / `.csv`.
Runtime ~520 s for 5 sites × both models × 4 variants; uses feature caches only
(no raw download).

### Four original sites (60 incidents, pooled)

| Method | Model | Events | PR-AUC | FP/day | Minute precision | Firewall | Link |
|---|---|---:|---:|---:|---:|---:|---:|
| Frozen + local normal_only (baseline) | Primary | 22/60 | 0.3868 | 2.65 | 0.724 | 5/15 | 0/13 |
| Affine | Primary | 17/60 | **0.4241** | **0.29** | **0.913** | 0/15 | 0/13 |
| Quantile | Primary | **33/60** | 0.2593 | 21.23 | 0.192 | 8/15 | 2/13 |
| Affine + localcal | Primary | 27/60 | 0.4225 | 4.48 | 0.628 | 7/15 | 0/13 |
| Quantile + localcal | Primary | 25/60 | 0.3690 | 4.74 | 0.613 | 8/15 | 0/13 |
| Frozen + local normal_only (baseline) | NetFlow candidate | 24/60 | 0.4165 | 2.53 | 0.741 | 6/15 | 0/13 |
| Affine | NetFlow candidate | 19/60 | 0.4035 | **0.51** | **0.895** | 2/15 | 0/13 |
| Quantile | NetFlow candidate | 28/60 | 0.4194 | 5.84 | 0.507 | 7/15 | 0/13 |
| **Affine + localcal** | **NetFlow candidate** | **29/60** | **0.4587** | **2.65** | **0.711** | **8/15** | 0/13 |
| Quantile + localcal | NetFlow candidate | 28/60 | 0.4232 | 3.12 | 0.657 | 9/15 | 0/13 |

### Wuhan (20 incidents, 90,651 device-minutes)

| Method | Model | Events | PR-AUC | FP/day | Minute precision | Main detections |
|---|---|---:|---:|---:|---:|---|
| Frozen + local normal_only (baseline) | Primary | 2/20 | 0.1406 | 1.93 | 0.605 | resource 2/3 |
| Affine | Primary | 2/20 | **0.2536** | **0.00** | 1.000 | resource 2/3 |
| Quantile | Primary | **6/20** | **0.3006** | 1.78 | **0.842** | resource 3/3, link 2/4, routing 1/2 |
| Affine + localcal | Primary | 4/20 | 0.2101 | 2.82 | 0.617 | resource 3/3, firewall 1/7 |
| Quantile + localcal | Primary | 4/20 | 0.1796 | 3.27 | 0.471 | link 2/4 |
| Frozen + local normal_only (baseline) | NetFlow candidate | 2/20 | 0.2351 | **0.45** | 0.920 | resource 2/3 |
| Affine | NetFlow candidate | 4/20 | 0.2680 | 0.59 | 0.398 | resource 2/3, link 1/4, firewall 1/7 |
| Quantile | NetFlow candidate | **7/20** | **0.3913** | 1.19 | 0.601 | resource 3/3, link 2/4, firewall 1/7, service 1/4 |
| **Affine + localcal** | **NetFlow candidate** | **5/20** | **0.3281** | **1.49** | **0.727** | resource 3/3, firewall 2/7 |
| Quantile + localcal | NetFlow candidate | 5/20 | 0.2976 | **1.04** | 0.780 | link 2/4, resource 2/3 |

All-five pooled for **affine + localcal**: primary 31/80, PR-AUC 0.3693,
FP 4.15/day; candidate **34/80, PR-AUC 0.4250, FP 2.42/day** (firewall 10/22,
resource 22/22, routing 2/15, link 0/17, service 0/4). Four-site baseline was
primary 22/60, candidate 24/60; Wuhan baseline was 2/20 both.

## Interpretation and decision

1. **The shift is real and partly scale-driven**, concentrated in traffic-rate
   and packet-rate features, with extreme scale distortion on service-vm-1 and
   material shifts on border routers. It is not just a threshold/frozen-forest
   problem — but alignment still helps, so both are involved.
2. **Affine alignment alone is too conservative**: it greatly improves precision
   and cuts FP (four-site candidate 2.53 -> 0.51/day) but loses recall (24 ->
   19/60). On Wuhan it lifts candidate PR from 0.235 to 0.268 and gives 4/20
   with 0.59 FP/day, still low recall.
3. **Quantile alignment alone helps Wuhan the most** (candidate 2 -> 7/20
   events, PR 0.235 -> 0.391, link 2/4, service 1/4) but inflates FP at other
   sites (primary 21.23 FP/day on the four original sites; candidate 5.84) —
   not deployable as-is.
4. **Affine + local percentile recalibration is the most promising trade-off
   for the candidate**: four-site events 24 -> 29/60, PR-AUC 0.4165 -> 0.4587,
   FP floor roughly unchanged (2.53 -> 2.65/day), firewall 6 -> 8/15; Wuhan
   2 -> 5/20, PR 0.235 -> 0.328, FP 0.45 -> 1.49/day. Primary also improves
   events (22 -> 27/60) but its FP rises 2.65 -> 4.48/day.
5. **Still not enough and not promoted.** Four-site link stays 0/13 (candidate;
   primary 0/13) and Wuhan link is 0/4 under affine + localcal, service 0/4;
   Wuhan recall is only 5/20. The candidate edge over primary is also not
   uniformly larger under every variant. These are exploratory post-hoc
   variants across the same holdouts (multiple methods tried); treat
   affine+localcal as a **v0.4 hypothesis** to validate on new sites
   (Beida/Shanghai) with a pre-specified protocol, not a promoted method.
   The frozen 54-feature primary remains the default; the NetFlow candidate
   remains the preferred candidate.

## Files

- `scripts/diagnose_domain_shift.py` → `reports/domain_shift_wuhan_features.csv`, `_summary.csv`, `domain_shift_wuhan.json`, `domain_shift_site_comparison.csv`
- `src/ntad/adaptation.py` → `AffineAlignment`, `QuantileAlignment`
- `scripts/evaluate_feature_adaptation.py` → `reports/feature_adaptation_validation.json` / `.csv`
- `tests/test_adaptation.py` (2 tests; suite total 20)

## External follow-up: Beida fresh-site check

A pre-registered test on fresh site Beida confirmed the candidate direction: affine+localcal candidate 7/17 events, PR-AUC 0.4396, FP 2.38/day vs baseline local normal_only 3/17, 0.1708, 2.53; decision rule passed. Still link 0/4, routing 0/1, one site only; no promotion. See [BEIDA_VALIDATION.md](BEIDA_VALIDATION.md) and [PREREGISTRATION_BEIDA.md](PREREGISTRATION_BEIDA.md).

## Fresh-site results: Beida and Shanghai

Beida (pre-registered) passed the rule for affine+localcal: candidate 7/17, PR 0.4396, FP 2.38/day vs baseline 3/17, 0.1708, 2.53. Shanghai (pre-registered) did **not**: candidate 11/23, PR 0.4038, FP 2.08/day vs baseline 6/23, 0.2740, 0.60 (+1.48 > allowed +1.0). Fresh-site evidence is mixed; no promotion. See [BEIDA_VALIDATION.md](BEIDA_VALIDATION.md) and [SHANGHAI_VALIDATION.md](SHANGHAI_VALIDATION.md).
