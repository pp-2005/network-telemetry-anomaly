# Network Telemetry Sentinel

**Leakage-aware anomaly detection and fault triage for multimodal network telemetry.**

A research MVP built on the [AIOps 2026 Benchmark](https://github.com/RyanQT7/AIOps-2026-Benchmark) (Chengdu site). It detects network incidents from per-minute host, interface, and routing telemetry, ranks the device most likely responsible, and surfaces the signals that deviated most.

> Status (2026-12-28): v0.2 research prototype. After all seven non-Chengdu sites (120 incidents: four original + Wuhan + Beida + Shanghai), the frozen 54-feature primary with local normal_only calibration is the default: **33/120 events, PR-AUC 0.2715, 4.16 FP-min/day**. The 86-feature NetFlow candidate is the preferred candidate: **35/120, 0.3097, 3.65 FP-min/day** (firewall 7 vs 6/28; link 1/25; service 0/18 both). Pre-registered affine+localcal passed on Beida but failed the FP budget on Shanghai; no promotion. Rolling/budget/label-free calibration, naive topology context, and temporal deltas were negative or mixed (see DETECTION_GAP_ANALYSIS.md). Docker image builds and the API health/model/score smoke tests pass (DEPLOYMENT_VERIFICATION.md). No untouched benchmark site remains.

![External-phase anomaly score timeline](reports/figures/timeline_external.png)

## What it does

1. **Detect** an incident from 54 primary telemetry features (CPU/memory/disk, interface rates, BGP/OSPF state, route changes). A 32-feature NetFlow aggregate block (volumes, interface/protocol/port mix, flow-duration shares) forms the 86-feature v0.3 candidate evaluated by temporal and multi-site ablations.
2. **Localize** the top-scoring device as a root-cause candidate and explain the alert with its largest robust deviations from the normal baseline.
3. **Triage (experimental)** an incident window into a coarse fault family (`firewall`, `link`, `resource`, `routing`) using per-event deviation signatures.

The primary model is a **per-device Isolation Forest trained only on normal minutes**, with causal EMA(5) smoothing and per-device percentile calibration. No ground-truth labels are used to fit the detector.

## Dataset and leakage guardrails

| | Phase 1 (fit / calibration) | Phase 2 (external holdout) |
|---|---:|---:|
| Period (UTC) | 2026-08-19 04:00 → 2026-09-02 04:00 | 2026-09-17 04:00 → 2026-09-24 04:00 |
| Device-minutes | 181,291 | 90,720 |
| Devices | 9 (2 BR, 2 CR, 1 FW, 3 service VMs, 1 traffic VM) | same topology |
| Labelled incidents | 34 | 14 |
| Modalities | `node_metrics`, `interface_metrics`, `routing_metrics` | same + `netflow_5tuple_minute` aggregates (experimental) |

- **Temporal holdout only:** train/calibrate on Phase 1, evaluate on later Phase 2. No random row split.
- **Normal-only fitting:** rows inside labelled incidents plus a 3-minute recovery cooldown are excluded from training and calibration.
- **No target leakage:** labels are used only for evaluation, not as model inputs. The external threshold is fixed from a pre-specified tail rate (`alpha = 5e-4`), not tuned on Phase 2.
- **Operational metrics:** PR-AUC, event recall, false-alarm episodes per day, minute precision, detection latency, and top-1/top-3 root-cause accuracy.
- **NetFlow ablation (v0.2):** the raw NetFlow table adds 73.8M five-tuple-minute rows across three phases (29.4M Phase 1, 14.7M Phase 2, 29.7M Phase 3). It is streamed in chunks into 32 device-minute features for the four collector routers; the primary model stays frozen while the added block is evaluated separately.
- **Multi-site holdout (v0.2 addendum):** Guangzhou, Nanjing, Shenyang and Xian Phase 2 add 362,860 device-minutes and 60 labelled incidents, scored zero-shot with both frozen Chengdu-trained bundles after role-based device-ID mapping; no target-site fitting or threshold tuning.

Raw benchmark data is **not committed** (large, and the upstream repository does not currently include an explicit LICENSE/CITATION file). `scripts/fetch_data.py` downloads a reproducible slice into gitignored `data/`.

## Results

Primary operating point: `Isolation Forest + EMA(5)`, alert when site score ≥ **0.9995**. Site score is the highest calibrated device percentile at that minute.

| Metric | Phase 1 (calibration) | Phase 2 external |
|---|---:|---:|
| PR-AUC | 0.161 | **0.268** |
| ROC-AUC | 0.657 | 0.730 |
| Positive-minute base rate | 2.45% | 1.72% |
| Event recall | 6 / 34 (17.6%) | **4 / 14 (28.6%)** |
| False-alarm episodes / day | 2.21 | **1.31** |
| Minute precision | 0.516 | 0.675 |
| Mean / median detection latency | 2.97 / 2.60 min | 6.10 / 3.32 min |
| Top-1 root-cause accuracy (detected events) | 66.7% | **100% (4/4)** |
| Top-3 root-cause accuracy (detected events) | 83.3% | 100% (4/4) |

External PR-AUC is about **15.6× the positive-minute base rate** (0.268 vs 0.0172). Among the 4 detected external incidents, the top-scoring device was the labelled root cause each time.

**What was detected externally:** `bgp_session_down` on `br-2`, `process_pressure` on `service-vm-3`, a sustained `cpu_pressure` on `service-vm-1`, and `memory_pressure` on `service-vm-2`.

**Per-family external recall:** resource 3/4, routing 1/2, link 0/6, firewall 0/2. The current three modalities mainly expose host-resource and control-plane faults; link delay/loss and firewall policy faults are often invisible in host counters. NetFlow aggregation was the next planned modality and is evaluated below.

### NetFlow aggregate ablation across two unseen phases (v0.2, experimental)

We added 32 NetFlow features (8 volume, 16 traffic-mix, 8 flow-duration) and kept the detector, EMA span 5, percentile calibration and `alpha = 5e-4` threshold fixed. Full definitions and the Phase 2 holdout are in [docs/NETFLOW_ABLATION.md](docs/NETFLOW_ABLATION.md); the untouched later Phase 3 confirmatory holdout is in [docs/PHASE3_VALIDATION.md](docs/PHASE3_VALIDATION.md). Machine-readable results: `reports/netflow_ablation.csv`, `reports/phase3_holdout_ablation.csv`, `reports/phase3_holdout.json`, and `reports/pooled_holdout_summary.csv`.

**Phase 2 holdout (2026-09-17 to 09-24; 14 incidents, pre-specified in v0.2):**

| Variant | Features | PR-AUC | Link | Firewall | Events | FP/day |
|---|---:|---:|---:|---:|---:|---:|
| Baseline (frozen primary) | 54 | **0.268** | 0/6 | 0/2 | 4/14 | 1.31 |
| + duration shares (2) | 56 | 0.279 | **1/6** | 0/2 | 4/14 | 1.17 |
| + all NetFlow (32) | 86 | 0.206 | 0/6 | 0/2 | 3/14 | 0.44 |

**Phase 3 confirmatory holdout (2026-10-01 to 10-15; 43 incidents, 181,424 device-minutes, never used for selection):**

| Variant | Features | PR-AUC | Link | Firewall | Events | FP/day |
|---|---:|---:|---:|---:|---:|---:|
| Baseline (frozen primary) | 54 | 0.2985 | 1/13 | 0/7 | 11/43 | 4.23 |
| + duration shares (2) | 56 | 0.3029 | 1/13 | 0/7 | 11/43 | 3.58 |
| + volume (8) | 62 | 0.3599 | 1/13 | **1/7** | 13/43 | 1.61 |
| + all NetFlow (32) | 86 | **0.3941** | 1/13 | **1/7** | **13/43** | **0.44** |

**Pooled across both unseen holdouts (57 incidents):** baseline 15/57 events, link 1/19, firewall 0/9, routing 2/8, resource 12/21, 3.26 false alarms/day, minute precision 0.506. Full 32-feature NetFlow block: **16/57 events**, link 1/19, **firewall 1/9**, routing 2/8, resource 12/21, **0.44 false alarms/day**, minute precision **0.890**. The full block detected the first labelled firewall incident (`default_route_error`, Phase 3, 1.78 min latency) and lowers false alarms in both holdouts, though Phase 2 PR-AUC drops (0.268 -> 0.206) and one Phase 2 routing detection is traded for one Phase 3 firewall plus one Phase 3 routing detection.

**Verdict on Chengdu:** the Phase 2 link gain from the two duration-share features did **not** replicate on Phase 3 (same 11 events; link 1/13 with or without them). Pooled they add one link event (2/19 vs 1/19) but lose a routing event (1/8 vs 2/8) and have higher FP/day (2.77 vs 0.44 for the full block). The full NetFlow block therefore advanced to the **prospective multi-site validation** below.

### Prospective zero-shot multi-site validation (v0.2 addendum)

Both frozen Chengdu-trained models were scored unchanged on Phase 2 of four untouched sites (device IDs mapped to canonical Chengdu roles; no site-specific fitting or threshold calibration). Full protocol and event-level diffs: [docs/MULTISITE_VALIDATION.md](docs/MULTISITE_VALIDATION.md), `reports/multisite_validation.json`, `reports/multisite_validation_summary.csv`.

| Site (incidents) | Model | PR-AUC | Events | Firewall | Link | Resource | Routing | FP/day |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Guangzhou (19) | Frozen primary | 0.3642 | 5/19 | 0/3 | 0/3 | 5/6 | 0/7 | 7.27 |
| Guangzhou (19) | NetFlow candidate | **0.4022** | **6/19** | 0/3 | 0/3 | 5/6 | **1/7** | **4.01** |
| Nanjing (11) | Frozen primary | 0.2136 | **6/11** | **1/3** | 0/3 | 4/4 | **1/1** | 7.44 |
| Nanjing (11) | NetFlow candidate | **0.2305** | 4/11 | 0/3 | 0/3 | 4/4 | 0/1 | **4.08** |
| Shenyang (16) | Frozen primary | 0.2064 | 2/16 | 0/5 | 0/4 | 2/4 | 0/3 | 3.67 |
| Shenyang (16) | NetFlow candidate | **0.2459** | **3/16** | **1/5** | 0/4 | 2/4 | 0/3 | **1.03** |
| Xian (14) | Frozen primary | 0.2874 | 6/14 | **1/4** | 0/3 | 5/5 | 0/2 | 27.77 |
| Xian (14) | NetFlow candidate | **0.5406** | **7/14** | **1/4** | 0/3 | 5/5 | **1/2** | **7.35** |
| **Pooled (60)** | **Frozen primary** | 0.2537 | 19/60 | 2/15 | 0/13 | 16/19 | 1/13 | 11.54 |
| **Pooled (60)** | **NetFlow candidate** | **0.3587** | **20/60** | 2/15 | 0/13 | 16/19 | **2/13** | **4.11** |

**Multi-site verdict:** the candidate beats the frozen primary on PR-AUC and FP/day at **all four sites** (pooled PR-AUC 0.254 -> 0.359; FP/day 11.54 -> 4.11; minute precision 0.304 -> 0.597). But event recall increases by only one pooled routing incident (19 -> 20 of 60), firewall stays 2/15 with different events caught, **link is 0/13 for both**, and RCA among detected events is lower for the candidate (top-1 75.0% vs 84.2%). Zero-shot false alarms remain elevated for both relative to Chengdu calibration, so per-site normal-only threshold calibration is still required. The candidate is the preferred v0.3 candidate on ranking/false alarms; the deployed primary stays the frozen 54-feature bundle and no link/firewall recall gain is claimed.

### Per-site local calibration (v0.2 addendum)

The frozen forests were kept unchanged; only each site's per-device percentile reference was rebuilt from its earlier **Phase 1** calibration window and applied to the **Phase 2** holdout. `normal_only` excludes that site's Phase 1 incident windows + 3-minute cooldown from the reference only (no Phase 2 labels used); `label_free` uses every Phase 1 minute. Protocol and per-site tables: [docs/LOCAL_CALIBRATION.md](docs/LOCAL_CALIBRATION.md), `reports/calibrated_multisite_validation.json`, `reports/calibrated_multisite_validation_summary.csv`.

| Calibration | Model | PR-AUC | Events | Firewall | Link | Resource | Routing | FP/day | Min precision | Min recall |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| zero-shot | Primary | 0.2537 | 19/60 | 2/15 | 0/13 | 16/19 | 1/13 | 11.54 | 0.304 | 0.295 |
| zero-shot | NetFlow candidate | 0.3587 | 20/60 | 2/15 | 0/13 | 16/19 | 2/13 | 4.11 | 0.597 | 0.309 |
| local normal_only | Primary | 0.3868 | 22/60 | 5/15 | 0/13 | 17/19 | 0/13 | 2.65 | 0.724 | 0.335 |
| **local normal_only** | **NetFlow candidate** | **0.4165** | **24/60** | **6/15** | 0/13 | 17/19 | 1/13 | **2.53** | **0.741** | **0.357** |
| local label_free | Primary | 0.3349 | 11/60 | 0/15 | 0/13 | 11/19 | 0/13 | 0.40 | 0.800 | 0.152 |
| local label_free | NetFlow candidate | 0.3746 | 13/60 | 1/15 | 0/13 | 11/19 | 1/13 | 0.37 | 0.813 | 0.161 |

**Local calibration verdict:** normal-only per-site calibration fixes most of the zero-shot threshold shift for both models (primary 19 -> 22/60 events and 11.54 -> 2.65 FP/day; candidate 20 -> 24/60 and 4.11 -> 2.53). Under the same calibration the candidate keeps a small edge: +2 events (one firewall on Xian, one routing on Guangzhou), PR-AUC 0.4165 vs 0.3868, precision 0.741 vs 0.724, recall 0.357 vs 0.335, with slightly lower top-1 RCA (87.5% vs 90.9%). **Link remains 0/13 for both**, firewall recall is still only 6/15, and Nanjing regresses to 2/11 with 5.4-5.5 FP/day. Label-free calibration using all Phase 1 minutes over-corrects (FP ~0.4/day but recall collapses to 11-13/60) because incident scores contaminate the reference tail. No automatic promotion: candidate remains preferred v0.3 candidate; the deployed default stays the frozen 54-feature bundle.

### Operating curve and bootstrap uncertainty (v0.2 addendum)

At the local normal-only calibration point we swept alpha 5e-4 -> 2e-2 and ran a paired event-level bootstrap over the 60 incidents (5,000 resamples; [docs/OPERATING_CURVE.md](docs/OPERATING_CURVE.md), `reports/operating_curve_multisite_validation.json` / `.csv`).

- **The candidate's +2 event edge is not statistically significant.** Overall recall 36.7% primary (Wilson 95% 25.6-49.3%) vs 40.0% candidate (28.6-52.6%); paired bootstrap delta +3.3 pp, 95% CI [0.0, +8.3] pp, p(delta <= 0) = 0.132. Firewall +6.7 pp CI [0, +20] pp (p=0.355); routing +7.7 pp CI [0, +23.1] pp (p=0.360); link 0 vs 0.
- **Lowering the threshold is not a free win.** Link recall becomes non-zero only at alpha 0.002 (1/13 both models) where FP/day is 9.92 primary / 8.38 candidate; alpha 0.01 gives link 4/13 primary vs 3/13 candidate at 30-34 FP/day. No alpha reaches useful link/firewall recall at an acceptable false-alarm budget.
- Decision unchanged: no automatic promotion; candidate remains preferred v0.3 candidate pending link/firewall-specific features and a genuinely label-free contamination-robust calibration.

### Fifth-site stress test — Wuhan (v0.2 addendum)

Wuhan Phase 2 (90,651 device-minutes, 20 incidents: firewall 7, link 4, resource 3, routing 2, service 4) is a fifth unseen site evaluated after the four-site study; protocol and full numbers are in [docs/WUHAN_VALIDATION.md](docs/WUHAN_VALIDATION.md).

| Setting | Model | PR-AUC | Alerts / minute precision | Events | FP/day |
|---|---|---:|---|---:|---:|
| zero-shot | Primary | 0.0304 | 9,955/10,080 minutes; precision 0.034 | 20/20* | 0.30* |
| zero-shot | NetFlow candidate | 0.0304 | 9,978/10,080 minutes; precision 0.034 | 20/20* | 1.49* |
| local normal_only | Primary | 0.1406 | 42; precision 0.605 | 2/20 | 1.93 |
| local normal_only | NetFlow candidate | **0.2351** | 29; precision **0.920** | 2/20 | **0.45** |

\*Both frozen models collapse to **near-always-alert** zero-shot (98.8-99.0% of minutes; PR-AUC equals the 3.3% positive rate, ROC 0.453). The 20/20 event recall and low FP-episodes are artifacts of continuous alerts; minute precision 0.034 exposes the failure. Local normal_only calibration repairs alert volume but recall is only 2/20 (resource 2/3; firewall 0/7, link 0/4, routing 0/2, service 0/4). Candidate is less bad than primary after calibration but **both fail on Wuhan**. Cross-site generalization is not established; report Wuhan alongside the four-site results.

### Per-site normal training check

Does retraining the same forests from scratch on each site's own Phase 1 normal minutes fix Wuhan? **No.** Fresh site-local forests (54 primary / 86 candidate features, 21-24 s fit each) give on Wuhan: primary 3/20, PR-AUC 0.1034, FP 4.61/day; candidate 4/20, PR-AUC 0.1486, FP 5.50/day. On the four original sites, site-local training is not better than frozen+local percentile calibration (primary 22/60, FP 4.30 vs 2.65/day; candidate 25/60, FP 3.12 vs 2.53/day). All 5 sites pooled: primary 25/80, PR 0.3186, FP 4.36/day; candidate 29/80, PR 0.3570, FP 3.59/day (candidate firewall 7/22 vs 5/22, routing 3/15 vs 1/15; link 1/17 both, service 0/4 both). The remaining Wuhan gap is feature/task difficulty, not only frozen-forest transfer. Full tables: [docs/SITE_LOCAL_TRAINING.md](docs/SITE_LOCAL_TRAINING.md); reports `reports/site_local_training_validation*`; script `scripts/train_site_local.py`.

### Wuhan feature-level domain shift and feature adaptation (v0.3 addendum)

Compared Chengdu Phase 1 normal vs Wuhan Phase 1 normal per device×feature: 8/54 primary features have median |shift| > 1 Chengdu MAD on Wuhan (only 2/54 at each other site), and 11/54 have median KS > 0.30 (others 2-4). The traffic block is the distinguishing shift: tx/total/rx bytes 2.1 MAD median (KS 0.64), tx/total/rx packets 1.8 MAD (KS ~0.52), traffic_asymmetry 1.1 MAD; br-2 +6.3 MAD tx bytes, service-vm-1 **+393 MAD traffic and 202× scale**. `filesystem_used_ratio` is huge but shifts at **all** sites (8.7-10.6 MAD, KS~1.0), so not a Wuhan-specific explanation. Candidate NetFlow extras are shifted only on border routers (nf_ens4_bytes_share +60.8/+38.6 MAD on br-1/br-2).

Target-site feature alignment used frozen forests and target Phase 1 normal only: affine location/scale alignment to Chengdu normal; quantile marginal alignment; and +localcal (rebuild percentile reference on aligned target Phase 1 normal). Four original sites vs baseline frozen+local normal_only (primary 22/60, PR 0.3868, 2.65 FP/day; candidate 24/60, 0.4165, 2.53): **affine** primary 17/60, 0.4241, 0.29; candidate 19/60, 0.4035, 0.51; **quantile** primary 33/60, 0.2593, 21.23 FP/day; candidate 28/60, 0.4194, 5.84; **affine+localcal** primary 27/60, 0.4225, 4.48; candidate **29/60, 0.4587, 2.65**; **quantile+localcal** primary 25/60, 0.3690, 4.74; candidate 28/60, 0.4232, 3.12. On Wuhan the baseline is 2/20 both; quantile reaches 6/20 primary (PR 0.3006, 1.78 FP/day) and candidate **7/20 (PR 0.3913, 1.19)**, while affine+localcal gives primary 4/20 (0.2101, 2.82) and candidate 5/20 (0.3281, 1.49). All-five pooled affine+localcal candidate 34/80, PR 0.4250, 2.42/day; primary 31/80, 0.3693, 4.15/day. Link stays 0/13 on four sites and service 0/4. These are exploratory post-hoc variants on the same holdouts: **no promotion**; affine+localcal is a v0.4 hypothesis to test on new sites. Full details: [docs/WUHAN_DOMAIN_SHIFT.md](docs/WUHAN_DOMAIN_SHIFT.md); reports `reports/domain_shift_*`, `reports/feature_adaptation_validation*`; scripts `diagnose_domain_shift.py`, `evaluate_feature_adaptation.py`.

### Fresh-site pre-registered check — Beida (v0.4 evidence)

A pre-registration was committed before downloading Beida Phase 2 ([docs/PREREGISTRATION_BEIDA.md](docs/PREREGISTRATION_BEIDA.md), commit `7db2dd4`). Beida: 90,720 device-minutes, 17 incidents (service 7, link 4, resource 3, firewall 2, routing 1); Phase 1 calibration 181,417 device-minutes, 39 incidents. Zero-shot both frozen models again alert on **10,039/10,080 minutes (99.6%)** (PR-AUC 0.0264 ≈ 3.3% base rate, minute precision 0.0295), so event recall 17/17 is meaningless.

| Protocol | Model | Events | PR-AUC | ROC-AUC | FP/day | Min precision |
|---|---|---:|---:|---:|---:|---:|
| Baseline frozen + local normal_only | Primary | 3/17 | 0.1308 | 0.5920 | 3.27 | 0.500 |
| Baseline frozen + local normal_only | NetFlow candidate | 3/17 | 0.1708 | 0.7290 | 2.53 | 0.561 |
| **Pre-registered treatment: affine + localcal** | Primary | 4/17 | 0.1639 | 0.6879 | 5.35 | 0.422 |
| **Pre-registered treatment: affine + localcal** | **NetFlow candidate** | **7/17** | **0.4396** | **0.7630** | **2.38** | **0.862** |

**Decision rule passed for the candidate:** events 3→7, PR-AUC 0.1708→0.4396, FP/day 2.53→2.38 (not worse). Gain is mostly service 0/7→4/7; link stays 0/4, routing 0/1, firewall 1/2, resource 2/3. Candidate affine-only gives 6/17 at 0 FP/day and quantile+localcal gives 7/17 at 0.89 FP/day (secondary). This is fresh-site directional replication of the exploratory lead, but one site and recall only 41% — **not promoted**; next pre-register the same check on Shanghai. Full report: [docs/BEIDA_VALIDATION.md](docs/BEIDA_VALIDATION.md); reports `reports/beida_*`, `reports/feature_adaptation_beida_validation*`.

### Fresh-site pre-registered check — Shanghai (v0.4 confirmatory outcome)

A second pre-registration was committed before downloading Shanghai data ([docs/PREREGISTRATION_SHANGHAI.md](docs/PREREGISTRATION_SHANGHAI.md), commit `b5f3a90`). Shanghai Phase 2: 90,720 device-minutes, 23 incidents (resource 7, service 7, firewall 4, link 4, routing 1); Phase 1 calibration 181,336 device-minutes, 48 incidents. Zero-shot again collapsed: primary 9,931/10,080 (98.5%) and candidate 9,970/10,080 (98.9%) alert minutes; PR-AUC 0.0346, minute precision 0.0346/0.0344, so 23/23 event recall is meaningless.

| Protocol | Model | Events | PR-AUC | ROC-AUC | FP/day | Min precision |
|---|---|---:|---:|---:|---:|---:|
| Baseline: frozen + local normal_only | Primary | 6/23 | 0.2345 | 0.7424 | 0.60 | 0.631 |
| Baseline: frozen + local normal_only | NetFlow candidate | 6/23 | 0.2740 | 0.8043 | 0.60 | 0.631 |
| Treatment: affine + localcal | Primary | 9/23 | 0.3932 | 0.7734 | 1.64 | 0.725 |
| Treatment: affine + localcal | NetFlow candidate | **11/23** | **0.4038** | 0.7972 | **2.08** | 0.585 |

**Pre-registered decision rule NOT satisfied for the candidate on Shanghai:** events 6→11 ✓, PR-AUC 0.2740→0.4038 ✓, but FP/day 0.60→2.08 is **+1.48 > the allowed +1.0** ✗. Do not relax the threshold after seeing the result. Combined fresh-site evidence is **mixed**: Beida passed the rule, Shanghai failed the FP-budget criterion despite improving recall/PR. Secondary `quantile+localcal` candidate reached 11/23, PR 0.4585, FP 1.34/day, but it was not the pre-registered primary treatment and cannot reverse the outcome. Treatment families (candidate): firewall 2/4, link 2/4, resource 4/7, routing 1/1, service 2/7. **No untouched benchmark site remains; no promotion** — frozen 54-feature primary default, NetFlow candidate preferred, affine+localcal remains an unconfirmed lead. Full report: [docs/SHANGHAI_VALIDATION.md](docs/SHANGHAI_VALIDATION.md); reports `reports/shanghai_*`, `reports/feature_adaptation_shanghai_validation*`.

### False-alarm-budget threshold calibration (v0.4 addendum)

Because fixed alpha=5e-4 gave site-level FP 0.45-5.54/day, we chose thresholds per site/model/method from **Phase 1 normal site-score alert minutes/day** (not episode counts — a near-continuous alert is one episode) to target **5 or 15 alert-minutes/day**, then applied them unchanged to Phase 2 (all 7 sites, 120 incidents; exploratory, no untouched site remains).

At the 5/day budget (pooled): candidate **baseline normal_only 35/120 events, PR 0.3097, FP minutes 3.57/day**; **affine+localcal 52/120, PR 0.4273, FP minutes 6.06/day**, episode FP/day 2.19 vs 1.90; quantile+localcal 50/120, PR 0.3979, 5.97 min/day. Primary baseline 33/120, 0.2715, 4.22; primary affine 44/120, 0.3386, 7.26. At 15/day: candidate affine 55/120 (PR 0.4273) but 18.78 actual FP minutes/day vs baseline 45/120, 0.3097, 11.06. **The Phase 1 budget is not guaranteed on Phase 2**: Shanghai affine at a 5/day target still has 11/23 events with **13.55** alert-minutes/day (2.8x expected), so it does not rescue the pre-registered failure; Beida affine remains within budget (7/17, 2.97/day vs baseline 3/17, 3.71). No promotion; budget calibration is a better diagnostic, not a solution to temporal drift. Full numbers: [docs/BUDGETED_CALIBRATION.md](docs/BUDGETED_CALIBRATION.md); reports `reports/budgeted_calibration_validation.*`; script `scripts/evaluate_budgeted_calibration.py`.

### Rolling recent-normal (online) calibration — negative result (v0.4 addendum)

Rebuilding per-device percentile references from the previous K days of **unlabelled** Phase 2 scores (rolling 1/3/7 days; day 0 from the last K days of Phase 1 normal_only) does not work. Over all 7 sites (120 incidents), candidate static Phase 1 normal_only is **35/120, PR 0.3097, 3.65 FP-min/day**; rolling 1 day gives **51/120 but PR 0.2239 and 12.58 FP-min/day**, rolling 3 days 49/120, 0.2426, 10.78, rolling 7 days 44/120, 0.2199, 9.96. Primary follows the same pattern (33/120 → 45/42/38, PR 0.2715 → 0.196/0.215/0.193, FP-min 4.16 → 12.51/10.53/9.75). At Wuhan candidate recall rises 2→7-8/20 but FP-min jumps 0.30→13-15/day and PR drops; Beida stays 3/17 with higher FP; Shanghai reaches 11/23 but PR falls to ~0.19 and FP-min 18-25/day. Recent unlabelled windows are contaminated by incidents and adapt to the drift, so this does not fix calibration. No promotion. Full report: [docs/ONLINE_CALIBRATION.md](docs/ONLINE_CALIBRATION.md); reports `reports/online_calibration_validation.*`; script `scripts/evaluate_online_calibration.py`.

### Topology-aware neighbour-context features — negative result (v0.4 addendum)

Built a device graph from **intra-site shared networks** in `metadata__links.csv` (core/mid/access; cross-site transit and eBGP excluded). For 23 traffic/error/routing/resource signals, added 23 `ctx_peer_absz_mean__<feature>` columns: mean clipped |robust z| across same-network neighbours (robust centres/scales from each site's Phase 1 normal). Trained per-site 54-feature primary (35/120 events overall, PR 0.2859, 5.89 FP-min/day) vs 77-feature topology primary (31/120, PR 0.2467, 6.73 FP-min/day) with identical per-site normal-training settings. Topology did not improve link (2→0) or service (1→0); site effects were inconsistent (Wuhan PR 0.103→0.218, FP-min 5.35→0.45 with same 3 events; Nanjing +1 routing but worse PR/FP; Xian/Shanghai lost events). No promotion; this naive neighbour-average formulation is rejected. Next topology attempt needs edge/interface-specific and lagged propagation features. Report: [docs/TOPOLOGY_FEATURES.md](docs/TOPOLOGY_FEATURES.md); reports `reports/topology_features_validation.*`; code `src/ntad/topology.py`, `scripts/evaluate_topology_features.py`.

### Temporal-delta context features — negative result (v0.4 addendum)

Adding 23 per-device one-minute absolute delta-z features (`ctx_delta_absz__*`, 77 total) to per-site primary training lowered all-7 events **35→27/120**, PR **0.2859→0.2654**, ROC 0.721→0.684 (FP-min 5.89→4.18). Link 2→1/25, routing 2→0/17, service 1→0/18. Deltas add noise and do not expose the missing link/service/routing events; not promoted. Report: [docs/TEMPORAL_FEATURES.md](docs/TEMPORAL_FEATURES.md); reports `reports/temporal_features_validation.*`; code `scripts/evaluate_temporal_features.py`.

![Model comparison](reports/figures/model_comparison.png)

| Model | Split | PR-AUC | Events detected | False alarms / day | Mean latency (min) |
|---|---|---:|---:|---:|---:|
| Robust z top-3 baseline | Phase 1 calibration | 0.051 | 21/34 | 57.5 | 7.16 |
| Robust z top-3 baseline | Phase 2 external | 0.028 | 6/14 | 57.5 | 5.15 |
| Isolation Forest EMA(5) — **primary** | Phase 1 calibration | 0.161 | 6/34 | 2.21 | 2.97 |
| Isolation Forest EMA(5) — **primary** | Phase 2 external | 0.268 | 4/14 | 1.31 | 6.10 |
| Supervised HGB (experimental) | Phase 1 in-sample | 0.998 | 32/34 | 0.00 | 1.75 |
| Supervised HGB (experimental) | Phase 1 time-block OOF | 0.133 | 7/34 | 2.36 | 5.29 |
| Supervised HGB (experimental) | Phase 2 external | 0.528 | 6/14 | 3.65 | 0.95 |

### Why the supervised model is not the headline

A site-level HistGradientBoosting classifier hit PR-AUC 0.998 in-sample. Under 4-fold contiguous time-block cross-validation on Phase 1 it collapsed to 0.133. Its external PR-AUC of 0.528 is unstable rather than trustworthy. It is kept in the repo as a documented negative result: **always validate temporal models out-of-time before believing a high score.**

The robust z baseline at the same percentile threshold fires far too often (57.5 false alarms/day) because many raw-signal z-scores are heavy-tailed. The lightly smoothed Isolation Forest is both more precise and more useful operationally.

### Fault-family triage (experimental)

ExtraTrees on 54 per-event maximum deviations: Phase 1 leave-one-event-out accuracy 55.9%, macro-F1 0.591; external accuracy 42.9% (equal to predicting the majority class), macro-F1 0.375. Only routing was cleanly separated externally; resource over-predicts. With 34 training events this is a demonstration of the pipeline, **not a reliable classifier**.

## Quick start

Requires Python 3.11+ (validated on Python 3.13, Windows).

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate
pip install -e .

# Download the benchmark slice (~452 MB + ~229 MB + ~454 MB zipped; extract is several GB).
python scripts/fetch_data.py --phase 1 --site chengdu --part 1
python scripts/fetch_data.py --phase 2 --site chengdu --part all
python scripts/fetch_data.py --phase 3 --site chengdu --part all

# Optional: unseen Phase 2 sites for zero-shot multi-site validation.
for s in guangzhou nanjing shenyang xian; do
  python scripts/fetch_data.py --phase 2 --site "$s" --part all
done

python -m ntad.pipeline          # features -> train -> evaluate -> reports + artifacts
python scripts/validate_holdout.py --train-phase 1 --test-phase 3 --site chengdu  # confirmatory holdout + ablation
python scripts/summarize_holdouts.py  # pooled two-holdout table
python scripts/fit_netflow_candidate.py  # fit 86-feature candidate on Chengdu Phase 1 normal minutes
python scripts/validate_multisite.py --sites guangzhou,nanjing,shenyang,xian --prefix multisite
python scripts/calibrate_multisite.py --sites guangzhou,nanjing,shenyang,xian --prefix calibrated_multisite
python scripts/operating_curve.py  # alpha sweep + paired bootstrap at local calibration
python scripts/train_site_local.py --sites guangzhou,nanjing,shenyang,xian,wuhan --prefix site_local_training
python scripts/diagnose_domain_shift.py --site wuhan --compare-sites guangzhou,nanjing,shenyang,xian,wuhan
python scripts/evaluate_feature_adaptation.py --sites guangzhou,nanjing,shenyang,xian,wuhan --methods affine,quantile --prefix feature_adaptation
python scripts/evaluate_feature_adaptation.py --sites beida --methods affine,quantile --prefix feature_adaptation_beida
python -m unittest discover -s tests -v
```

On Windows PowerShell, set `$env:PYTHONPATH='src'` if you run modules without installing the package. The pipeline downloads nothing itself; cached feature tables under `artifacts/` are reused when present. Old cached feature tables without the NetFlow columns are rebuilt automatically. Use `python -m ntad.pipeline --rebuild-features` to force rebuilding from `data/ext/`; this streams the multi-GB NetFlow CSVs in chunks and takes several minutes. `scripts/fetch_data.py` falls back to direct GitHub release asset URLs if the unauthenticated release API is rate-limited.

### Serve the API and dashboard

```bash
python -m uvicorn ntad.api:app --host 127.0.0.1 --port 8000
python -m uvicorn ntad.dashboard:app --host 127.0.0.1 --port 8501
```

- Dashboard: <http://127.0.0.1:8501/> — external-phase replay, incident review with top deviating signals, model comparison, rejected experiment, caveats.
- API docs: <http://127.0.0.1:8000/docs>
- `GET /health`, `GET /api/v1/model`, `POST /api/v1/score`

`POST /api/v1/score` accepts a batch of wide telemetry records (`timestamp`, `device`, optional `node_type`, plus feature values). Records are sorted per device and the detector's EMA is applied across the batch; send recent history per device for best fidelity. Missing feature cells are filled with zero and counted in the response. The response includes site score, alert flag, top device, per-device percentiles, and top deviating signals.

Docker (build after running the pipeline; artifacts are mounted read-only):

```bash
docker compose up --build
```

This was validated with the local uvicorn servers; the Docker image was not built in the development sandbox.

## Project layout

```text
network-telemetry-anomaly/
├── scripts/                   # fetch_data.py, validate_holdout.py, summarize_holdouts.py,
│                              # fit_netflow_candidate.py, validate_multisite.py, calibrate_multisite.py
├── src/ntad/
│   ├── features.py            # per-device-minute feature engineering (54 primary + 32 NetFlow signals)
│   ├── ablation.py            # fixed-threshold NetFlow modality ablation
│   ├── multisite.py           # role-based device canonicalization + pooled multi-site metrics
│   ├── calibration.py         # per-site local percentile reference calibration
│   ├── uncertainty.py         # Wilson intervals + paired event-level bootstrap
│   ├── detectors.py           # robust z baseline + per-device Isolation Forest (EMA)
│   ├── supervised.py          # experimental site-level HGB + time-block OOF
│   ├── triage.py              # experimental fault-family classifier
│   ├── evaluation.py          # incident/alert metrics, latency, false-alarm episodes
│   ├── pipeline.py            # reproducible train/evaluate/report entry point
│   ├── api.py                 # FastAPI scoring service
│   ├── dashboard.py + static/ # zero-JS-dependency dashboard served by FastAPI
│   └── labels.py              # ground-truth event loader
├── tests/                     # 22 unittest cases (features, detectors, metrics, API, NetFlow, multi-site/calibration/uncertainty/adaptation/topology helpers)
├── reports/                   # metrics.json, ablation CSVs, phase3_holdout.json, multisite_validation*, calibrated_multisite_validation*, operating_curve*, wuhan_*, figures
├── docs/MODEL_CARD.md, docs/ROADMAP.md, docs/NETFLOW_ABLATION.md, docs/PHASE3_VALIDATION.md, docs/MULTISITE_VALIDATION.md, docs/LOCAL_CALIBRATION.md, docs/OPERATING_CURVE.md, docs/WUHAN_VALIDATION.md, docs/SITE_LOCAL_TRAINING.md, docs/WUHAN_DOMAIN_SHIFT.md, docs/PREREGISTRATION_BEIDA.md, docs/BEIDA_VALIDATION.md, docs/PREREGISTRATION_SHANGHAI.md, docs/SHANGHAI_VALIDATION.md, docs/BUDGETED_CALIBRATION.md, docs/ONLINE_CALIBRATION.md, docs/TOPOLOGY_FEATURES.md, docs/DETECTION_GAP_ANALYSIS.md, docs/RCA_ALL_INCIDENTS.md, docs/DEPLOYMENT_VERIFICATION.md
└── Dockerfile, docker-compose.yml, Makefile, .github/workflows/ci.yml
```

## Design notes

- **Feature engineering:** duplicate device-minutes are averaged; interface counters are summed per device; cumulative counters (`carrier_changes`, route-change totals) are differenced so trees do not learn wall-clock trends. OSPF/BGP states become counts (peers up, full neighbors, low-uptime sessions, non-full neighbors). NetFlow five-tuple-minute rows are streamed in chunks and aggregated to per-device-minute volume, interface/protocol/port mix, flow-record and flow-duration features for collector routers.
- **Why per-device models:** roles differ strongly (BR/CR speak BGP/OSPF; VMs do not). One forest per device learns role-specific normal behavior. Non-routing devices carry zeros for routing signals, with an explicit `has_routing_telemetry` flag.
- **Explanation:** reported `top_signals` are the largest robust z-score deviations of the top device at first alert relative to the training-normal median/MAD. They are triage evidence, not causal attribution and not SHAP values.
- **Evaluation:** a short 3-minute cooldown after a labelled incident ends is ignored for false-alarm counting (recovery tail) but never counted as a true positive. False alarms are clustered into episodes (gap ≤ 2 minutes).
- **Raw data and license:** raw data stays outside git. The benchmark repository currently has no explicit LICENSE/CITATION file, so check terms with the upstream authors before redistributing data or using it commercially. The code license is not yet selected.

## Limitations and what I would do next

- Two unseen Chengdu phases (14 + 43 incidents) plus zero-shot validation on four unseen sites (60 incidents); per-site incident counts are small and confidence intervals are wide.
- Primary recall is low (15/57 pooled; link 1/19, firewall 0/9) at the conservative threshold. On Phase 2 lowering `alpha` to 0.002 raised recall to 5/14 but also raised false alarms to 12.3/day — see `reports/metrics.json`.
- The full 32-feature NetFlow block is a promising v0.3 candidate, not yet the primary: pooled events 16/57 vs 15/57, firewall 1/9 vs 0/9, FP/day 3.26 -> 0.44, but Phase 2 PR-AUC fell (0.268 -> 0.206). The duration-share link gain from Phase 2 (0/6 -> 1/6) did not replicate on Phase 3 (1/13 either way). Service KPIs and topology-graph context remain untested.
- Zero-shot multi-site validation (Guangzhou, Nanjing, Shenyang, Xian; 60 incidents): the candidate beats the frozen primary on PR-AUC and FP/day at all four sites (pooled PR-AUC 0.254 -> 0.359, FP/day 11.54 -> 4.11, precision 0.304 -> 0.597), but pooled events only move 19 -> 20/60, firewall stays 2/15, link is 0/13 for both and RCA among detected events is lower. Zero-shot FP/day is still elevated versus Chengdu, so per-site normal-only threshold calibration is required before promotion or any cross-site production claim.
- Local normal-only percentile calibration (Phase 1 reference, forests frozen) improves both models: candidate 20 -> 24/60 events, firewall 2 -> 6/15, FP/day 4.11 -> 2.53, PR-AUC 0.359 -> 0.417; primary 19 -> 22/60, firewall 2 -> 5/15, FP/day 11.54 -> 2.65. Candidate edges primary under the same calibration but link stays 0/13 for both, Nanjing regresses to 2/11, and normal_only uses calibration-period incident labels for exclusion; label-free calibration over-corrects (11-13/60 recall). Per-site calibration without calibration labels (clean baseline or contamination-robust tail fit) and link-specific features are the next blockers.
- Bootstrap over 60 incidents shows the candidate's local-calibration recall edge is not statistically significant (+3.3 pp overall, 95% CI [0, +8.3] pp; firewall +6.7 pp CI [0, +20] pp). Raising alpha to 0.002 recovers only 1/13 link events at 8-10 FP/day; useful link recall needs alpha 0.01-0.02 (30-50 FP/day).
- **Fifth-site stress test (Wuhan, 20 incidents): both frozen models fail.** Zero-shot they alert on 98.8-99.0% of minutes (PR-AUC 0.0304 equals the 3.3% base rate; minute precision 0.034), so 20/20 event recall is meaningless. Local normal_only calibration cuts alerts to 42/29 minutes but recall is only 2/20 for both (resource only; firewall 0/7, link 0/4, routing 0/2, service 0/4). Cross-site generalization is not established; report this failure with the four-site results.
- **Per-site normal retraining does not fix Wuhan:** fresh forests on Wuhan Phase 1 normal give primary 3/20 (PR 0.1034, FP 4.61/day) and candidate 4/20 (PR 0.1486, FP 5.50/day); on four sites retraining is not better than frozen+local calibration (FP 4.30/3.12 vs 2.65/2.53 at 22/25 vs 22/24 events). Candidate keeps a small edge but link/service remain weak.
- **Wuhan domain shift is feature-level:** traffic-rate and packet-rate features shift broadly (2.1/1.8 MAD median, KS ~0.64/0.52), service-vm-1 is an extreme 202× scale outlier, and border-router NetFlow shares shift 39-61 MAD. Frozen forests + target-site affine alignment + local percentile recalibration is exploratory-positive for candidate on four sites (29/60, PR 0.4587, FP 2.65/day vs baseline 24/60, 0.4165, 2.53) but Wuhan remains only 5/20 with 1.49 FP/day; not promoted. Pure quantile alignment helps Wuhan (7/20 candidate) but causes 21/day primary FP at other sites.
- **Beida fresh-site check passed the pre-registered rule for adaptation:** affine+localcal candidate 7/17 events, PR-AUC 0.4396, FP 2.38/day vs local-normal_only baseline 3/17, 0.1708, 2.53 (primary 4/17, 0.1639, 5.35); zero-shot again alerts 99.6% minutes. Link 0/4 and routing 0/1 remain; one fresh site only — no promotion, Shanghai next.

- **Shanghai confirmatory check did NOT pass the pre-registered rule:** affine+localcal candidate 11/23 events (vs 6/23 baseline), PR 0.4038 (vs 0.2740) but FP 2.08 vs 0.60/day (+1.48 > allowed +1.0); primary 9/23, 0.3932, 1.64. Zero-shot again alerts 98.5-98.9% of minutes. Secondary quantile+localcal candidate 11/23, PR 0.4585, FP 1.34/day is exploratory only. Fresh-site evidence mixed; no untouched site left; no promotion.

- **Budgeted threshold calibration does not guarantee the budget out-of-time:** targeting 5 alert-min/day from Phase 1 normal, candidate affine+localcal gets 52/120 events (PR 0.4273) vs baseline 35/120 (0.3097), but actual Phase 2 false-alarm minutes are 6.06/day vs 3.57 and Shanghai affine is 13.55/day (2.8x expected, 11/23 events vs baseline 6/23). At 15/day target candidate affine 55/120 but 18.78 actual. No promotion.

- **Rolling recent-normal (online) calibration is a negative result:** using previous K days of unlabelled Phase 2 scores (K=1/3/7) raises candidate events 35→51/49/44 of 120 but lowers PR-AUC 0.3097→0.224/0.243/0.220 and raises FP minutes 3.65→12.58/10.78/9.96 per day. No promotion.
- **Recency-limited Phase 1 reference is mixed:** last-7-day candidate 46/120 events, PR 0.3175, FP-min 6.88/day vs full-Phase1 35/120, 0.3097, 3.65; last 1-3 days reach 54/120 but FP-min 9.5-10.8/day and lower PR. Not promoted; full 14-day Phase 1 normal_only stays default. See [docs/RECENT_PHASE1_REFERENCE.md](docs/RECENT_PHASE1_REFERENCE.md).

- **Naive topology neighbour-context features are a negative result:** adding 23 mean-neighbour |z| columns to site-local primary lowered events 35→31/120, PR 0.2859→0.2467 and raised FP-min 5.89→6.73/day; link recall 2→0 and service 1→0. No promotion.
- **Signed peer-relative topology context is a modest positive lead, not promoted:** replacing mean |z| with own z minus mean neighbour z yields 36/120 events (vs 35 base), PR 0.3124 vs 0.2859, FP-min 4.96 vs 5.89/day, firewall 8 vs 6/28, but service 0/18, link 2/25 and routing 1/17 remain; Shanghai gains 7→9 events. No untouched site remains; treat as exploratory.
- **Lagged neighbour absolute z (t−1) is a negative result:** 32/120 events, PR .2363, FP-min 7.09/day vs base 35/120, .2859, 5.89; link 1/25, service 0/18. Simple lagged propagation context does not help.
- **Lagged signed peer-relative z (t−1):** modest exploratory positive — 36/120 events, PR .3132, FP-min 5.53/day vs base 35, .2859, 5.89; firewall 8/28, routing 3/17, but service 0/18 and not clearly better than same-time signed context (.3124, 4.96 FP-min). Not promoted.
- **Gap after all 7 sites (120 incidents):** frozen normal_only resource 25/32 but firewall 6-7/28, link 1-2/25, routing 1-2/17, service 0/18. Service-level KPIs, interface-aligned/lagged topology, and routing control-plane event features are the next needs; see [docs/DETECTION_GAP_ANALYSIS.md](docs/DETECTION_GAP_ANALYSIS.md).
- **Ensemble OR** of affine candidate + signed-lag topology primary: 47/120 events, PR .3661, FP-min 8.99/day vs affine alone 43/120, .3632, 5.09; AND is 32/120 at 1.62 FP-min/day. No clear frontier gain; no promotion. See [docs/ENSEMBLE.md](docs/ENSEMBLE.md).
- **Multisite triage (7-site leave-one-site-out):** accuracy 45.8%, macro-F1 0.402 (majority 26.7%); per-class recall firewall 11%, link 4%, resource 75%, routing 71%, service 83%. Abstention at p≥0.7 improves accuracy to 61.5% but covers only 10.8% events; not operationally useful. See [docs/MULTISITE_TRIAGE.md](docs/MULTISITE_TRIAGE.md).
- **RCA over all 120 incidents:** top-1 25.0% primary / 25.8% candidate, top-3 25.8% / 27.5% (detected-only 90.9% / 88.6% top-1). Detection is the bottleneck; high detected-only RCA should not be read as end-to-end accuracy. See [docs/RCA_ALL_INCIDENTS.md](docs/RCA_ALL_INCIDENTS.md).
- The triage classifier is too small-sample and resource-biased. Future work: event-level features across topology neighbors, cost-sensitive calibration, and a separate abstain option.
- An optional next phase is an incident-summary assistant (RAG/LLM over alerts, top signals, and topology) with grounded citations and faithfulness evaluation — but only after detection is trustworthy.

## Resume bullets (measured, not aspirational)

- Built a leakage-aware network telemetry anomaly detection pipeline on the AIOps 2026 benchmark: engineered 54 host/interface/routing signals across 181k device-minutes, trained per-device Isolation Forests on normal data only, and evaluated on a later unseen phase.
- Achieved external PR-AUC 0.268 vs 0.0172 base rate, detected 4/14 incidents at 1.31 false alarms/day, mean detection latency 6.1 minutes, and identified the labelled root-cause device as top-1 for all 4 detected incidents.
- Caught a supervised overfitting trap (in-sample PR-AUC 0.998 → time-block OOF 0.133), validated on two unseen Chengdu phases (57 incidents), and ran a fixed-threshold NetFlow ablation showing a pooled firewall gain (0/9 → 1/9) and 3.26 → 0.44 false alarms/day, while the Phase 2 link gain did not replicate on Phase 3.
- Prospectively validated the NetFlow candidate zero-shot on four additional sites (60 incidents): PR-AUC rose 0.254 → 0.359 and false alarms/day fell 11.54 → 4.11 at all four sites, while pooled event recall moved only 19 → 20/60 and link recall stayed 0/13 for both models — kept the frozen primary as default pending per-site threshold calibration.
- Added per-site local percentile calibration (forests frozen, Phase 1 normal-only reference): candidate reached 24/60 events, firewall 6/15, PR-AUC 0.417 and 2.53 false alarms/day vs primary 22/60, 5/15, 0.387 and 2.65; link stayed 0/13 and label-free calibration over-corrected (13/60 recall), so no automatic promotion.

## Citation

Dataset: AIOps 2026 Benchmark, `RyanQT7/AIOps-2026-Benchmark` — <https://github.com/RyanQT7/AIOps-2026-Benchmark> (source data and label provenance belong to the benchmark authors).
