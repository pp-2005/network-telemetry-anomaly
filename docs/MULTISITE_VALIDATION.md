# Prospective multi-site validation (v0.2 addendum)

## Question

Do the frozen 54-feature primary detector and the frozen 86-feature full-NetFlow
candidate transfer to other sites **without site-specific fitting, feature
changes, or threshold tuning**?

## Protocol

- **Sites (chosen before scoring by archive size/feasibility, not model
  performance):** Guangzhou, Nanjing, Shenyang, Xian — four non-Chengdu sites.
- **Holdout windows:** Phase 2 for each site, 2026-09-17 04:00 -> 2026-09-24
  04:00 UTC (3 archives each), never used for fitting or selection:
  90,704 + 90,720 + 90,720 + 90,716 = **362,860 device-minutes**, **60 labelled
  incidents**: resource 19, firewall 15, link 13, routing 13.
- **Features:** each site's Phase 2 features were built with the same chunked
  pipeline as Chengdu (node/interface/routing + 32 NetFlow aggregates). Only
  Phase 2 files were fetched for the target sites; no target-site Phase 1
  fitting data was used.
- **Frozen primary:** `artifacts/model.joblib`, 54 features, Isolation Forest
  per device, EMA span 5, fitted only on Chengdu Phase 1 normal minutes; alert
  at calibrated percentile >= 0.9995 (alpha = 5e-4).
- **Frozen full-NetFlow candidate:** `artifacts/model_netflow_candidate.joblib`,
  86 features (the 54 primary features + 8 volume + 16 mix + 8 flow-duration),
  same detector settings/seed and the same Chengdu Phase 1 normal-minute fit;
  frozen metadata in `reports/netflow_candidate_metadata.json`.
- **Zero-shot device mapping:** all eight sites share the same nine roles
  (br-1, br-2, cr-1, cr-2, fw, service-vm-1..3, traffic-vm). Target-site device
  IDs and event root causes were mapped by role to the canonical Chengdu IDs
  (e.g. `guangzhou-br-1` -> `chengdu-br-1`) before scoring; feature values,
  calibration, and the decision threshold were unchanged. No target-site labels
  were used for fitting or calibration.
- **Reproduce:**
  ```powershell
  $env:PYTHONPATH='src'
  python scripts/fit_netflow_candidate.py
  python scripts/validate_multisite.py --sites guangzhou,nanjing,shenyang,xian --prefix multisite
  ```
  Outputs: `reports/multisite_validation.json`, `reports/multisite_validation.csv`,
  `reports/multisite_validation_summary.csv`, `reports/multisite_validation_events.csv`.
  (Feature caches `artifacts/features_phase2_<site>.parquet` were built from the
  Phase 2 archives.)

## Per-site results (Phase 2, zero-shot)

| Site | Model | PR-AUC | ROC-AUC | Events | Firewall | Link | Resource | Routing | FP/day | Min precision | Min recall |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Guangzhou (19) | Frozen primary | 0.3642 | 0.7407 | 5/19 | 0/3 | 0/3 | 5/6 | 0/7 | 7.27 | 0.542 | 0.303 |
| Guangzhou (19) | NetFlow candidate | **0.4022** | 0.7397 | **6/19** | 0/3 | 0/3 | 5/6 | **1/7** | **4.01** | **0.715** | **0.325** |
| Nanjing (11) | Frozen primary | 0.2136 | 0.6927 | **6/11** | **1/3** | 0/3 | 4/4 | **1/1** | 7.44 | 0.351 | **0.303** |
| Nanjing (11) | NetFlow candidate | **0.2305** | **0.7053** | 4/11 | 0/3 | 0/3 | 4/4 | 0/1 | **4.08** | **0.468** | 0.251 |
| Shenyang (16) | Frozen primary | 0.2064 | 0.7142 | 2/16 | 0/5 | 0/4 | 2/4 | 0/3 | 3.67 | 0.407 | 0.104 |
| Shenyang (16) | NetFlow candidate | **0.2459** | **0.7494** | **3/16** | **1/5** | 0/4 | 2/4 | 0/3 | **1.03** | **0.742** | **0.108** |
| Xian (14) | Frozen primary | 0.2874 | 0.7710 | 6/14 | **1/4** | 0/3 | 5/5 | 0/2 | 27.77 | 0.201 | 0.446 |
| Xian (14) | NetFlow candidate | **0.5406** | **0.8030** | **7/14** | **1/4** | 0/3 | 5/5 | **1/2** | **7.35** | **0.555** | **0.504** |

## Pooled across four unseen sites (60 incidents)

| Metric | Frozen primary (54 feats) | Full-NetFlow candidate (86 feats) | Change |
|---|---:|---:|---:|
| PR-AUC (pooled site-minutes) | 0.2537 | **0.3587** | +0.1050 |
| ROC-AUC | 0.7049 | **0.7260** | +0.0211 |
| Events detected | 19/60 (31.7%) | **20/60 (33.3%)** | +1 event |
| Firewall recall | 2/15 | 2/15 | same count, different events |
| Link recall | 0/13 | 0/13 | no link events detected |
| Resource recall | 16/19 | 16/19 | same |
| Routing recall | 1/13 | **2/13** | +1 event |
| False alarms per day | 11.54 | **4.11** | -64.4% |
| Minute precision / recall | 0.304 / 0.295 | **0.597 / 0.309** | precision +0.293 |
| Mean / median latency (detected) | 3.37 / 2.53 min | 3.36 / 2.45 min | similar |
| Top-1 / top-3 RCA among detected | 84.2% / 89.5% | 75.0% / 80.0% | lower |
| Root device alerted (all events) | 26.7% | 25.0% | lower |

The candidate has **higher PR-AUC and lower FP/day on every one of the four
sites**, and also higher minute precision on every site. However, the event
recall gain is only one pooled incident and is not consistent by site.

### Event-level changes

Candidate gains and losses relative to the frozen primary (same threshold):

- **Gains:** Guangzhou routing `wrong_default_route` on `fw` (2.35 min,
  top device `cr-1`), Shenyang firewall `rule_order_error` on `fw`
  (11.02 min, top `cr-1`), Xian firewall `port_block` on `fw` (1.62 min, top
  `cr-1`), Xian routing `wrong_default_route` on `fw` (1.47 min, top `cr-1`).
- **Losses:** Nanjing firewall `rate_limit` on `fw`, Nanjing routing
  `bgp_route_flap` on `br-2`, Xian firewall `cpu_pressure` on `fw`.
- Net firewall count is unchanged (2/15): the candidate catches different
  firewall incidents, not more. Five of the seven changed incidents are rooted
  on `fw`, and the top-scoring device is `cr-1` in the gains — event detection
  improves in those cases but **top-1 root-cause attribution is wrong**.

## Interpretation and decision

- **What replicated:** the NetFlow candidate's ranking and false-alarm
  advantage is consistent across four unseen sites (4/4 higher PR-AUC, 4/4
  lower FP/day) and does not require site labels. It remains a stronger v0.3
  candidate than the primary on these operational metrics.
- **What did not replicate:** link detection. Both models catch **0/13** link
  incidents zero-shot on the four new sites, despite the primary catching 1/13
  on Chengdu Phase 3 and the candidate 1/13 on Chengdu Phase 3. Firewall recall
  is only 2/15 zero-shot and equal between models. The pooled +1 event is a
  routing event, not a firewall or link gain.
- **Calibration caveat:** zero-shot FP/day is still elevated for both models
  (candidate 4.11/day vs 0.44/day on Chengdu Phase 3) because the frozen
  percentile calibration is Chengdu-specific. Lower FP on every site is a
  relative win, not evidence that the frozen threshold is production-ready
  across sites.
- **RCA caveat:** candidate top-1/top-3 RCA among detected events is lower than
  the frozen primary on these sites; the extra NetFlow anomaly signal does not
  by itself localize the labelled root cause.
- **Recommended status:** the full NetFlow block is the preferred v0.3
  **primary candidate** on ranking and false-alarm evidence (prospective,
  four sites), but it is **not promoted automatically** here: it did not
  improve link or firewall recall zero-shot, and its event-recall edge is one
  incident with site-level losses, and zero-shot FP/day is still elevated.
  Follow-up per-site local calibration is in
  [LOCAL_CALIBRATION.md](LOCAL_CALIBRATION.md); the frozen 54-feature bundle
  remains the default meanwhile.

## Follow-up: per-site local calibration

Rebuilding only the per-device percentile reference from each site's Phase 1
calibration window (forests frozen) improves both models. With the normal-only
Phase 1 reference, the candidate reaches 24/60 events, firewall 6/15, PR-AUC
0.4165 and 2.53 FP/day vs primary 22/60, 5/15, 0.3868 and 2.65. Link stays
0/13 for both; label-free all-Phase-1 calibration over-corrects to 11-13/60
recall because incident scores contaminate the reference tail. The candidate
remains the preferred v0.3 candidate, not auto-promoted. See
[LOCAL_CALIBRATION.md](LOCAL_CALIBRATION.md).

## Fifth-site stress test (Wuhan)

A later fifth site, Wuhan Phase 2 (90,651 device-minutes, 20 incidents), is a
negative stress test for both frozen models: zero-shot alerts cover 98.8-99.0%
of minutes (PR-AUC 0.0304 = 3.3% base rate; minute precision 0.034), and local
normal_only calibration recovers only 2/20 events for both. The four-site
conclusion does not generalize automatically. See
[WUHAN_VALIDATION.md](WUHAN_VALIDATION.md) and `reports/wuhan_*`.
