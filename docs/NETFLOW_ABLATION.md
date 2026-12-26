# NetFlow aggregate ablation (v0.2)

## Question

Does adding NetFlow-derived aggregates to the 54-feature baseline improve
incident recall for **link** and **firewall** faults on the temporal holdout,
without hurting other fault families or false-alarm rate?

## Data and feature construction

- Source: AIOps 2026 Benchmark, Chengdu site, `netflow_5tuple_minute_readable`
  table. NetFlow is collected by the four BR/CR routers (`br-1`, `br-2`,
  `cr-1`, `cr-2`) on `ens4` and `ens5`; FW and VM devices have no collector rows.
- Phase 1: 29,367,550 5-tuple-minute rows. Phase 2: 14,686,912 rows.
- The raw CSV is several GB per phase and is streamed in 1M-row chunks
  (`ntad.features._read_netflow`) into additive per-device-minute sums; only the
  derived feature columns are kept in the feature table.
- Device keys are mapped from NetFlow short keys (`br1` -> `br-1`) using
  `metadata/nodes.csv` when present, with a regex fallback for offline unit tests.
- Non-collector devices and minutes without NetFlow rows are zero-filled.
- Features use the current minute's aggregate only (as with the v0.1 interface
  and routing features); no labels or future rows are used in feature generation.

### Feature blocks (32 features)

**Volume (8):** `nf_log_bytes`, `nf_log_packets`, `nf_log_rows`,
`nf_log_flow_records`, `nf_log_bytes_per_packet`, `nf_log_bytes_per_row`,
`nf_log_packets_per_row`, `nf_records_per_row`.

**Traffic mix (16):** interface share (`nf_ens4_bytes_share`, `nf_ens4_rows_share`),
protocol shares (`nf_tcp_bytes_share`, `nf_udp_bytes_share`, `nf_tcp_rows_share`),
destination-port share and log bytes for active service ports 80, 1053, 8080, 179
and 5201 (10 features), and `nf_multi_record_share` (rows whose
`flow_record_count` >= 2).

**Flow duration (8):** from `last_seen - first_seen` of each aggregate row,
`nf_log_dur_mean_ms`, `nf_log_dur_max_ms`, shares of flows longer than
100 ms / 500 ms / 1 s / 10 s (`nf_gt100ms_share`, `nf_gt500ms_share`,
`nf_long_flow_1s_share`, `nf_long_flow_10s_share`), and log counts
`nf_log_long_flows_1s`, `nf_log_long_flows_10s`.

The main ablation also reports a two-feature duration-share subset
(`nf_gt100ms_share`, `nf_gt500ms_share`) because it carried most of the
link-delay signal in Phase 1 diagnostics.

## Protocol

- Detector and decision rule are held fixed across all variants: per-device
  Isolation Forest (200 trees, `max_samples=4096`, `random_state=42`), causal
  EMA span 5, per-device training-normal percentile calibration, site score =
  max device percentile, alert at >= 0.9995 (`alpha = 5e-4`).
- Fitted on Phase 1 normal minutes only (incident windows + 3-minute recovery
  cooldown excluded). Phase 2 is the external holdout and its threshold is not
  tuned.
- The v0.1 54-feature model remains the frozen primary model. All NetFlow
  variants below are experimental ablations.
- Caveat on interpretation: Phase 1 event windows were inspected to design the
  duration features, and the external ablation was also inspected during
  development. The single link event gained externally should therefore be
  treated as **exploratory**, not a confirmed generalization improvement.
- Duration uses the source `first_seen`/`last_seen` timestamps inside the same
  exported minute bucket. The upstream data description notes these timestamps
  can fall outside the bucket; a production stream must respect collector export
  delay before scoring.

## Results

Regenerate with `PYTHONPATH=src python -m ntad.pipeline --rebuild-features`;
the full machine-readable table is in `reports/netflow_ablation.csv` and
`reports/metrics.json` under `netflow_ablation`.

### Phase 1 (fit/calibration)

| Variant | Features | PR-AUC | Events | Link | Firewall | Resource | Routing | FP/day |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| baseline | 54 | 0.1610 | 6/34 | 0/11 | 0/8 | 4/7 | 2/8 | 2.21 |
| +volume | 62 | 0.1848 | 9/34 | 0/11 | 2/8 | 4/7 | 3/8 | 1.91 |
| +mix | 70 | 0.1700 | 8/34 | 0/11 | 1/8 | 4/7 | 3/8 | 2.06 |
| +duration shares (2) | 56 | 0.1770 | 7/34 | 1/11 | 0/8 | 4/7 | 2/8 | 2.21 |
| +duration (8) | 62 | 0.1902 | 7/34 | 1/11 | 0/8 | 4/7 | 2/8 | 2.21 |
| +volume+mix | 78 | 0.1809 | 9/34 | 0/11 | 2/8 | 4/7 | 3/8 | 1.40 |
| +all NetFlow (32) | 86 | 0.1810 | 9/34 | 0/11 | 2/8 | 4/7 | 3/8 | 1.40 |

### Phase 2 (external holdout)

| Variant | Features | PR-AUC | Events | Link | Firewall | Resource | Routing | FP/day | Mean latency (min) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| baseline | 54 | 0.2677 | 4/14 | 0/6 | 0/2 | 3/4 | 1/2 | 1.31 | 6.10 |
| +volume | 62 | 0.2378 | 3/14 | 0/6 | 0/2 | 3/4 | 0/2 | 0.44 | 2.86 |
| +mix | 70 | 0.2185 | 3/14 | 0/6 | 0/2 | 3/4 | 0/2 | 0.58 | 2.86 |
| +duration shares (2) | 56 | 0.2787 | 4/14 | 1/6 | 0/2 | 3/4 | 0/2 | 1.17 | 5.34 |
| +duration (8) | 62 | 0.2461 | 4/14 | 1/6 | 0/2 | 3/4 | 0/2 | 1.02 | 5.09 |
| +volume+mix | 78 | 0.2090 | 3/14 | 0/6 | 0/2 | 3/4 | 0/2 | 0.44 | 2.86 |
| +all NetFlow (32) | 86 | 0.2055 | 3/14 | 0/6 | 0/2 | 3/4 | 0/2 | 0.44 | 2.86 |
| NetFlow only (router-only IF) | 32 | 0.0277 | 0/14 | 0/6 | 0/2 | 0/4 | 0/2 | 0.15 | - |

`NetFlow only` is fit on the four collector routers only (the other five devices
have no NetFlow telemetry and cannot be scored by that model); the primary
family totals are still over all 14 external events.

## Phase 2 findings (pre-specified holdout)

1. **Firewall recall did not improve on Phase 2.** External firewall recall stayed 0/2 in
   every Phase 2 variant. Phase 1 calibration showed +volume/+mix catching 2/8 firewall
   windows, but that did not transfer to the external phase.
2. **Link recall improved by exactly one event, only with flow duration.**
   The two-feature duration-share variant raised external link recall from 0/6
   to 1/6 and Phase 1 link recall from 0/11 to 1/11. The external event is the
   `delay` incident `groundtruth_0917040000_0924040000_45` (latency 11.8 min, top
   device `chengdu-br-2`; labelled root cause is `chengdu-traffic-vm`, so event
   detection improved but top-1 RCA did not). On Phase 1 the duration variants
   detect `groundtruth_0819040000_0902040000_232` (delay).
3. **On Phase 2, volume/mix features trade overall recall for fewer false alarms.** The
   full 32-feature block improved Phase 1 calibration (events 6 -> 9/34,
   firewall 0 -> 2/8, FP/day 2.21 -> 1.40), but externally it reduced events
   from 4/14 to 3/14 (losing the routing detection), reduced PR-AUC from 0.268
   to 0.206 and did not catch any link/firewall event. Adding volume/mix on top
   of duration also removed the single link detection.
4. **The positive duration signal is small and mixed.** The duration-share
   variant improves external PR-AUC slightly (0.2677 -> 0.2787) and FP/day
   (1.31 -> 1.17) but loses external routing recall (1/2 -> 0/2) and still has
   0/2 firewall recall. With 14 external incidents (6 link, 2 firewall), one
   event is weak evidence; confidence intervals are wide.
5. **Decision at v0.2:** the primary production model stayed the 54-feature v0.1
   model because the Phase 2 gains were small or negative. NetFlow aggregates
   were exposed as an experimental ablation without regressing the primary
   operating point. See the Phase 3 confirmation below and
   [PHASE3_VALIDATION.md](PHASE3_VALIDATION.md) for the updated decision.

## Phase 3 confirmation (v0.2 addendum)

A second, later, unseen Chengdu phase (2026-10-01 to 10-15; 181,424
device-minutes, 43 incidents) was scored with the **frozen primary bundle**
and the **same pre-specified ablation variants**, fitted on Phase 1 only.

| Variant | Features | Phase 3 PR-AUC | Events | Link | Firewall | Routing | FP/day |
|---|---:|---:|---:|---:|---:|---:|---:|
| Frozen primary (baseline) | 54 | 0.2985 | 11/43 | 1/13 | 0/7 | 1/6 | 4.23 |
| + duration shares (2) | 56 | 0.3029 | 11/43 | 1/13 | 0/7 | 1/6 | 3.58 |
| + volume (8) | 62 | 0.3599 | 13/43 | 1/13 | **1/7** | 2/6 | 1.61 |
| + all NetFlow (32) | 86 | **0.3941** | **13/43** | 1/13 | **1/7** | **2/6** | **0.44** |

- Pooled over both unseen holdouts (57 incidents): baseline 15/57 events,
  firewall 0/9, link 1/19, FP/day 3.26; full NetFlow block **16/57**, firewall
  **1/9**, link 1/19, FP/day **0.44**, minute precision 0.506 -> 0.890.
- The full block added a `default_route_error` firewall incident on Phase 3
  (latency 1.78 min) and a `wrong_default_route` routing incident, with no
  losses on Phase 3. Phase 2 still had PR-AUC 0.268 -> 0.206 and one routing
  loss; the two phases disagree on PR-AUC ranking.
- The Phase 2 duration-share link gain **did not replicate**: Phase 3 stayed
  at 11/43 events and 1/13 link with or without the two shares. Pooled, duration
  shares move link 1/19 -> 2/19 but routing 2/8 -> 1/8 and FP/day only 3.26 ->
  2.77, while the full block has the lowest FP/day and catches the firewall event.
- **Updated decision after Phase 3:** the full 32-feature NetFlow block became
  the **v0.3 candidate** for prospective multi-site validation. The frozen
  54-feature bundle stayed the deployed primary; Phase 3 is a single site and
  the pooled event-recall gain was one firewall incident (1/9 vs 0/9). The
  multi-site validation below then tested both bundles zero-shot on four more
  sites.

## What to try next

- Add service KPIs (DNS/HTTP latency/error) for firewall/service faults instead
  of relying on aggregate packet counts.
- Explore per-flow or sequence features (retransmission-like patterns, flow
  duration quantiles per endpoint) and multi-site validation; do not tune the
  operating point on this single 7-day external phase.
- Run a prospective multi-site validation of the frozen primary vs the full
  NetFlow candidate (the next blocker for promoting it to primary).

## Prospective multi-site validation (v0.2 addendum)

The frozen 54-feature primary and the frozen 86-feature full-NetFlow candidate
were scored zero-shot (no target-site fitting or threshold tuning, device IDs
mapped by role) on Phase 2 of four additional sites: Guangzhou, Nanjing,
Shenyang and Xian (362,860 device-minutes, 60 incidents). Full protocol and
event-level diffs are in [MULTISITE_VALIDATION.md](MULTISITE_VALIDATION.md).

| Metric (4 sites, 60 incidents) | Frozen primary | Full-NetFlow candidate |
|---|---:|---:|
| PR-AUC (pooled site-minutes) | 0.2537 | **0.3587** |
| Events detected | 19/60 | **20/60** |
| Firewall / link / resource / routing | 2/15 · 0/13 · 16/19 · 1/13 | 2/15 · 0/13 · 16/19 · **2/13** |
| False alarms per day | 11.54 | **4.11** |
| Minute precision / recall | 0.304 / 0.295 | **0.597 / 0.309** |
| Top-1 / top-3 RCA among detected | 84.2% / 89.5% | 75.0% / 80.0% |

The candidate's PR-AUC and FP/day advantages replicate at **all four** sites
(PR-AUC 0.364→0.402, 0.214→0.231, 0.206→0.246, 0.287→0.541; FP/day 7.27→4.01,
7.44→4.08, 3.67→1.03, 27.77→7.35). But pooled event recall moves only 19 → 20
of 60, firewall stays 2/15 (different incidents), link stays **0/13 for both**,
and candidate RCA among detected events is lower. Zero-shot FP/day is still
high relative to Chengdu; the candidate is the preferred v0.3 candidate on
ranking/false alarms, but is not promoted automatically and the default stays
the frozen 54-feature bundle pending per-site normal-only threshold calibration.
- If combining modalities, calibrate each modality score separately on Phase 1
  and report incremental recall at a fixed false-alarm budget.
