# Model card — Network Telemetry Sentinel v0.2

## Model details
- **Primary detector (frozen from v0.1):** per-device Isolation Forest (200 trees, `max_samples=4096`, random_state=42) on 54 primary numeric features, fitted only on normal minutes from Phase 1. The primary operating point and its metrics are unchanged in v0.2.
- **NetFlow candidate (v0.3, not yet primary):** 32 additional device-minute features (8 volume, 16 mix, 8 flow-duration) computed for the four collector routers. Across two unseen Chengdu phases it improves pooled false-alarm rate and detects the first labelled firewall incident, but Phase 2 PR-AUC drops. In prospective zero-shot validation on four additional sites it beats the frozen primary on PR-AUC and FP/day at all four sites, but pooled event recall moves only 19 -> 20/60 and link recall is 0/13 for both (see below and `docs/MULTISITE_VALIDATION.md`).
- **Scoring:** raw anomaly score = negative mean path length; causal EMA with span 5 per device; per-device empirical percentile against training-normal scores; site score = max device percentile.
- **Alert rule:** alert when site score ≥ 0.9995 (alpha = 5e-4 per device-minute).
- **Auxiliary outputs:** top deviating signals from robust median/MAD z-scores; top device as root-cause candidate; experimental fault-family classifier and supervised detector kept for research comparison only.

## Intended use
- Research and portfolio demonstration of leakage-safe anomaly detection on network telemetry.
- Offline incident replay, triage support, and a template for adding new telemetry modalities.

## Out-of-scope / not intended
- Autonomous remediation, traffic steering, or paging in production without human review.
- Claims of generalization beyond Chengdu or beyond the tested period.
- Using top deviating signals as causal proof. They are statistical deviations only.

## Training data
- AIOps 2026 Benchmark, Chengdu site, Phase 1: 2026-08-19 04:00 → 2026-09-02 04:00 UTC.
- 181,291 device-minute rows; 175,986 normal rows used for fitting/calibration (34 labelled incidents + 3-minute cooldown excluded).
- Primary modalities: node host metrics, interface metrics, routing metrics. NetFlow aggregates are computed in the v0.2 feature table but used only in the experimental ablation; service KPIs are still not used.

## Evaluation data
- External holdout: Chengdu Phase 2, 2026-09-17 04:00 → 2026-09-24 04:00 UTC; 90,720 device-minutes; 14 incidents (34 training incidents in Phase 1).
- Confirmatory holdout: Chengdu Phase 3, 2026-10-01 04:00 → 2026-10-15 03:59 UTC; 181,424 device-minutes; 43 incidents (resource 17, link 13, firewall 7, routing 6). Scored with the frozen primary bundle and the same pre-specified ablation variants; never used for fitting or selection.
- Multi-site zero-shot holdout: Guangzhou, Nanjing, Shenyang and Xian Phase 2 (2026-09-17 → 2026-09-24 UTC), 362,860 device-minutes total, 60 incidents (resource 19, firewall 15, link 13, routing 13). Both frozen bundles scored after role-based device-ID mapping; no target-site fitting or calibration.
- Fifth-site stress test: Wuhan Phase 2 (same window), 90,651 device-minutes, 20 incidents (firewall 7, link 4, resource 3, routing 2, service 4). Both frozen bundles fail here (see below).

## Metrics at the fixed operating point

| Metric | Phase 1 calibration | Phase 2 external |
|---|---:|---:|
| PR-AUC | 0.161 | 0.268 |
| ROC-AUC | 0.657 | 0.730 |
| Event recall | 6/34 (17.6%) | 4/14 (28.6%) |
| Minute precision / recall | 0.516 / 0.128 | 0.675 / 0.156 |
| False-alarm episodes per day | 2.21 | 1.31 |
| Mean / median latency (min) | 2.97 / 2.60 | 6.10 / 3.32 |
| Top-1 / top-3 RCA among detected | 66.7% / 83.3% | 100% / 100% (n=4) |

External per-family recall: resource 3/4, routing 1/2, link 0/6, firewall 0/2.

### v0.2 NetFlow ablation at the same operating point (`alpha = 5e-4`)

| Variant | n features | Phase 1 PR-AUC / events | External PR-AUC / events | External link | External firewall | External routing | External FP/day |
|---|---:|---|---|---:|---:|---:|---:|
| Primary baseline | 54 | 0.161 / 6/34 | **0.268 / 4/14** | 0/6 | 0/2 | 1/2 | 1.31 |
| + duration shares (2) | 56 | 0.177 / 7/34 | 0.279 / 4/14 | **1/6** | 0/2 | 0/2 | 1.17 |
| + all NetFlow (32) | 86 | 0.181 / 9/34 | 0.206 / 3/14 | 0/6 | 0/2 | 0/2 | 0.44 |

- **On Phase 2, firewall recall did not improve** (0/2 in every variant).
- **On Phase 2, link recall improved by one event** (0/6 -> 1/6, a delay incident) only with the two flow-duration share features (`nf_gt100ms_share`, `nf_gt500ms_share`); Phase 1 also gained one link event (0/11 -> 1/11). The full NetFlow block caught no Phase 2 link/firewall event and reduced Phase 2 events to 3/14. The duration gain did not replicate on Phase 3, so the v0.1 primary model remained the deployed default entering the multi-site validation below.

### Phase 3 confirmatory holdout (v0.2 addendum)

| Variant | n features | Phase 3 PR-AUC / events | Phase 3 link / firewall / routing | Phase 3 FP/day |
|---|---:|---|---|---:|
| Frozen primary (baseline) | 54 | 0.2985 / 11/43 | 1/13, 0/7, 1/6 | 4.23 |
| + duration shares (2) | 56 | 0.3029 / 11/43 | 1/13, 0/7, 1/6 | 3.58 |
| + volume (8) | 62 | 0.3599 / 13/43 | 1/13, 1/7, 2/6 | 1.61 |
| + all NetFlow (32) | 86 | **0.3941 / 13/43** | 1/13, **1/7**, 2/6 | **0.44** |

Pooled over Phase 2 + Phase 3 (57 incidents): frozen primary 15/57 events, link 1/19, firewall 0/9, routing 2/8, FP/day 3.26, minute precision 0.506; full NetFlow block **16/57**, link 1/19, firewall **1/9**, routing 2/8, FP/day **0.44**, minute precision **0.890**. The full block added the first detected firewall incident on Phase 3 (`default_route_error`, latency 1.78 min, top device `chengdu-cr-1`, root `chengdu-fw`; top-1 RCA wrong) and a routing incident, with no Phase 3 losses. The Phase 2 duration-share link gain did not replicate on Phase 3 (same 11/43 events, link 1/13 either way).

### Prospective zero-shot multi-site validation (v0.2 addendum)

Both bundles (54-feature primary and 86-feature full-NetFlow candidate), fitted only on Chengdu Phase 1 normal minutes, were scored unchanged on Phase 2 of four unseen sites after mapping device IDs by role to canonical Chengdu names.

| Metric (4 sites, 60 incidents) | Frozen primary | NetFlow candidate |
|---|---:|---:|
| PR-AUC (pooled site-minutes) | 0.2537 | **0.3587** |
| Events detected | 19/60 | **20/60** |
| Firewall / link / resource / routing | 2/15 · 0/13 · 16/19 · 1/13 | 2/15 · 0/13 · 16/19 · **2/13** |
| False alarms per day | 11.54 | **4.11** |
| Minute precision / recall | 0.304 / 0.295 | **0.597 / 0.309** |
| Top-1 / top-3 RCA among detected | 84.2% / 89.5% | 75.0% / 80.0% |

The candidate has higher PR-AUC and lower FP/day at **every** site (per-site PR-AUC 0.364→0.402, 0.214→0.231, 0.206→0.246, 0.287→0.541; FP/day 7.27→4.01, 7.44→4.08, 3.67→1.03, 27.77→7.35), but pooled event recall gains only one routing incident, firewall count is equal with different incidents caught, and link detection is zero for both. RCA among detected events is lower for the candidate. Zero-shot FP/day remains elevated relative to Chengdu, so per-site normal-only calibration is still required before promotion; the default remains the frozen 54-feature bundle.

### Per-site local calibration (v0.2 addendum)

Forests stay frozen; each site's per-device percentile reference is rebuilt from its Phase 1 calibration window and applied to Phase 2. `normal_only` excludes Phase 1 labelled incident windows + cooldown from the calibration reference only (Phase 2 labels untouched); `label_free` uses all Phase 1 minutes. Full protocol: `docs/LOCAL_CALIBRATION.md`.

| Calibration | Model | PR-AUC | Events | Firewall | Link | Resource | Routing | FP/day | Min precision | Min recall | Top-1 RCA (detected) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| zero-shot | Primary | 0.2537 | 19/60 | 2/15 | 0/13 | 16/19 | 1/13 | 11.54 | 0.304 | 0.295 | 84.2% |
| zero-shot | NetFlow candidate | 0.3587 | 20/60 | 2/15 | 0/13 | 16/19 | 2/13 | 4.11 | 0.597 | 0.309 | 75.0% |
| local normal_only | Primary | 0.3868 | 22/60 | 5/15 | 0/13 | 17/19 | 0/13 | 2.65 | 0.724 | 0.335 | 90.9% |
| **local normal_only** | **NetFlow candidate** | **0.4165** | **24/60** | **6/15** | 0/13 | 17/19 | 1/13 | **2.53** | **0.741** | **0.357** | 87.5% |
| local label_free | Primary | 0.3349 | 11/60 | 0/15 | 0/13 | 11/19 | 0/13 | 0.40 | 0.800 | 0.152 | 90.9% |
| local label_free | NetFlow candidate | 0.3746 | 13/60 | 1/15 | 0/13 | 11/19 | 1/13 | 0.37 | 0.813 | 0.161 | 76.9% |

- Local normal-only calibration raises candidate recall 20 -> 24/60 and cuts FP/day 4.11 -> 2.53 (primary 19 -> 22/60 and 11.54 -> 2.65). Under the same calibration the candidate edges the primary on events (+2), firewall (6 vs 5/15), PR-AUC (0.4165 vs 0.3868), precision and recall, with slightly lower top-1 RCA. Link remains **0/13 for both**, firewall is still only 6/15, and Nanjing regresses to 2/11 with 5.4-5.5 FP/day.
- Label-free calibration using all Phase 1 minutes over-corrects (FP ~0.4/day but recall collapses to 11-13/60) because incident scores contaminate the reference tail. Candidate remains preferred v0.3 candidate; not auto-promoted; default remains the frozen 54-feature bundle. Next blocker: contamination-robust local calibration without calibration labels (or a verified clean baseline window), Nanjing diagnosis, and link-specific features.

### Operating curve and bootstrap (local normal-only calibration)

- At alpha 5e-4 the overall recall difference (candidate - primary) is +3.3 pp: 36.7% primary (Wilson 95% 25.6-49.3%) vs 40.0% candidate (28.6-52.6%); paired event-level bootstrap 95% CI [0, +8.3] pp, p(delta <= 0) = 0.132. Firewall delta +6.7 pp (95% CI [0, +20] pp, p=0.355); link 0 vs 0; routing +7.7 pp (CI [0, +23.1] pp, p=0.360). The candidate's recall edge is **not statistically significant** at n=60.
- Raising alpha lowers the threshold but is not a free win: alpha 0.002 gives link 1/13 for both at 8.4-9.9 FP/day; alpha 0.01-0.02 gives link 4-6/13 at 30-50 FP/day. No point reaches both useful link/firewall recall and an acceptable false-alarm budget. At alpha 0.01 primary link 4/13 vs candidate 3/13, so the candidate is not uniformly better at high alpha.
- Full table: `docs/OPERATING_CURVE.md`; reproducible via `python scripts/operating_curve.py` -> `reports/operating_curve_multisite_validation.json` / `.csv`.

### Fifth-site stress test: Wuhan fails

- Zero-shot on Wuhan (20 incidents), both frozen models alert on **98.8-99.0% of all minutes** (primary 9,955/10,080, candidate 9,978/10,080). PR-AUC is 0.0304 = the 3.3% positive-minute base rate and ROC-AUC is 0.453: no ranking signal. The apparent 20/20 event recall is meaningless at minute precision 0.034; low FP-episodes/day is an artifact of continuous alerts overlapping incident windows.
- After per-site normal_only calibration, alerts drop to 42 (primary) / 29 (candidate) minutes and FP/day to 1.93 / 0.45, but both models detect only **2/20** events (resource 2/3; firewall 0/7, link 0/4, routing 0/2, service 0/4); PR-AUC 0.1406 primary / 0.2351 candidate. Label_free is also 1/20.
- The candidate is less bad than primary after calibration but neither generalizes to Wuhan. Cross-site generalization is **not established**; the four-site result must be read with this fifth-site failure. See `docs/WUHAN_VALIDATION.md` and `reports/wuhan_*`.

### Per-site normal training check

- Fitting fresh 54/86-feature forests on each site's own Phase 1 normal minutes does **not** fix Wuhan: primary 3/20, PR-AUC 0.1034, FP 4.61/day; candidate 4/20, PR-AUC 0.1486, FP 5.50/day. On the four original sites it is not better than frozen+local percentile calibration: primary 22/60 FP 4.30 vs 2.65/day (PR 0.3775 vs 0.3868); candidate 25/60 FP 3.12 vs 2.53/day (PR 0.4198 vs 0.4165). All 5 sites: primary 25/80 PR 0.3186 FP 4.36; candidate 29/80 PR 0.3570 FP 3.59; link 1/17 both, service 0/4 both.
- The candidate keeps a small edge under local training, but the remaining Wuhan/service/link gap is feature/task difficulty, not merely transfer of frozen forests. See `docs/SITE_LOCAL_TRAINING.md`, `reports/site_local_training_validation*`.

### Wuhan feature-level domain shift and target-site feature alignment

- Phase 1 normal vs Chengdu Phase 1 normal: 8/54 primary features have median |shift| > 1 Chengdu MAD on Wuhan (other sites: 2/54); 11/54 have median KS > 0.30 (others 2-4). The traffic block is the Wuhan-specific shift: tx/total/rx bytes 2.1 MAD median, KS 0.64; packets 1.8 MAD, KS ~0.52; traffic_asymmetry 1.1 MAD. `filesystem_used_ratio` shifts hugely at **all** sites (8.7-10.6 MAD, KS 1.0) and is not Wuhan-specific. service-vm-1 traffic median is +393 Chengdu MAD with 202× scale; br-2 tx bytes +6.3 MAD. Candidate NetFlow extras shift mainly on border routers (nf_ens4_bytes_share +60.8/+38.6 MAD on br-1/br-2).
- Frozen forests + target-site **affine** alignment (Phase 1 normal median/MAD mapped to Chengdu) + **local percentile recalibration** on aligned target Phase 1 normal: four original sites candidate 29/60, PR-AUC 0.4587, FP 2.65/day (baseline frozen+local normal_only 24/60, 0.4165, 2.53); primary 27/60, 0.4225, 4.48/day (baseline 22/60, 0.3868, 2.65). Wuhan candidate 5/20, 0.3281, 1.49/day; primary 4/20, 0.2101, 2.82/day (baseline 2/20 both). All-five candidate 34/80, 0.4250, 2.42/day; primary 31/80, 0.3693, 4.15/day.
- Pure **quantile** alignment helps Wuhan more (primary 6/20, 0.3006; candidate 7/20, 0.3913; candidate link 2/4, service 1/4) but inflates false alarms at other sites (four-site primary 21.23 FP/day; candidate 5.84) and is not deployable as-is. Affine alone is too conservative (four-site candidate 19/60, 0.51 FP/day).
- These are exploratory post-hoc variants on the same holdouts. No promotion: frozen 54-feature primary remains default; affine+localcal is a v0.4 hypothesis to validate on new sites (Beida/Shanghai), not a claim. Link 0/13 (four sites) and service 0/4 remain. Full report: `docs/WUHAN_DOMAIN_SHIFT.md`; reports `reports/domain_shift_*`, `reports/feature_adaptation_validation*`.

### Beida fresh-site check (pre-registered; v0.4 evidence)

- [PREREGISTRATION_BEIDA.md](PREREGISTRATION_BEIDA.md) was committed (`7db2dd4`) before Beida data were downloaded. Beida Phase 2: 90,720 device-minutes, 17 incidents (service 7, link 4, resource 3, firewall 2, routing 1); Phase 1 calibration 181,417 device-minutes, 39 incidents.
- Zero-shot on Beida: both frozen models alert on **10,039/10,080 minutes (99.6%)**; PR-AUC 0.0264 ≈ base rate, ROC 0.374, minute precision 0.0295. Local normal_only baseline: candidate 3/17, PR 0.1708, FP 2.53/day; primary 3/17, 0.1308, 3.27/day.
- **Pre-registered treatment affine+localcal: candidate 7/17, PR 0.4396, ROC 0.763, FP 2.38/day, min precision 0.862** (primary 4/17, 0.1639, 5.35). Decision rule (more events, PR not lower, FP/day not > baseline+1.0) **passed for candidate**. Gain driven by service 0/7→4/7; link 0/4, routing 0/1, firewall 1/2, resource 2/3. Secondary: candidate affine-only 6/17 at 0 FP/day; quantile+localcal 7/17 at 0.89 FP/day.
- This is one fresh site with 17 incidents; recall is 41%; **not promoted**. Primary frozen 54-feature default stays; affine+localcal is a v0.4 candidate protocol to pre-register on Shanghai next. Full report: `docs/BEIDA_VALIDATION.md`, `reports/beida_*`, `reports/feature_adaptation_beida_validation*`.
### Shanghai confirmatory check (pre-registered; did not pass)

- [PREREGISTRATION_SHANGHAI.md](PREREGISTRATION_SHANGHAI.md) committed (`b5f3a90`) before Shanghai data were downloaded. Shanghai Phase 2: 90,720 device-minutes, 23 incidents (resource 7, service 7, firewall 4, link 4, routing 1); Phase 1 calibration 181,336 device-minutes, 48 incidents.
- Zero-shot: primary 9,931/10,080 and candidate 9,970/10,080 alert minutes (98.5-98.9%), PR-AUC 0.0346, minute precision ~0.034; event recall 23/23 is meaningless. Local normal_only baseline: primary and candidate 6/23, PR 0.2345 / 0.2740, both FP 0.60/day.
- Pre-registered affine+localcal: candidate **11/23**, PR **0.4038**, ROC 0.7972, **FP 2.08/day**; primary 9/23, 0.3932, 1.64. Rule: events more ✓ (6→11), PR not lower ✓, FP/day not more than baseline+1.0 ✗ (0.60→2.08 = +1.48). **Not supported**; do not relax the rule post-hoc.
- Secondary quantile+localcal candidate 11/23, PR 0.4585, FP 1.34/day (exploratory; not the primary treatment). Families under treatment: firewall 2/4, link 2/4, resource 4/7, routing 1/1, service 2/7.
- **Fresh-site evidence is mixed:** Beida passed; Shanghai failed the FP budget. All benchmark sites are now tested; **no promotion**. Frozen 54-feature primary stays default; NetFlow candidate stays preferred; affine+localcal remains unconfirmed. Full report: `docs/SHANGHAI_VALIDATION.md`, `reports/shanghai_*`, `reports/feature_adaptation_shanghai_validation*`.

### False-alarm-budget threshold calibration (exploratory, all 7 sites)

- Replacing fixed alpha by a threshold chosen on Phase 1 normal site-score alert-minutes/day (5 or 15/day) is a cleaner diagnostic than alpha, but **does not guarantee the Phase 2 budget** under temporal shift. At 5/day candidate baseline normal_only 35/120, PR 0.3097, actual 3.57 FP-min/day; affine+localcal 52/120, PR 0.4273, actual 6.06 FP-min/day (FP episodes 2.19 vs 1.90); quantile+localcal 50/120, 0.3979, 5.97.
- Shanghai affine at 5/day target is still 11/23 with 13.55 alert-min/day vs calibrated expectation 4.78 (2.8x) — does not rescue the preregistered failure. Beida affine remains within budget (7/17, 2.97 vs baseline 3/17, 3.71). At 15/day candidate affine 55/120 (PR 0.4273) but 18.78 actual FP-min/day vs baseline 45/120, 11.06.
- No promotion. Note: an episode-count budget implementation was discarded before use because continuous alerting collapses to one episode; use alert minutes/day. Full report: docs/BUDGETED_CALIBRATION.md, reports/budgeted_calibration_validation.*.

### Rolling recent-normal (online) calibration — negative result

- Rebuilding per-device percentile references from the previous K days of unlabelled Phase 2 scores (K=1/3/7; day 0 from last K days of Phase 1 normal_only) does not work. All 7 sites, candidate: static 35/120, PR 0.3097, 3.65 FP-min/day; rolling 1d 51/120, 0.2239, 12.58; 3d 49/120, 0.2426, 10.78; 7d 44/120, 0.2199, 9.96. Primary static 33/120, 0.2715, 4.16 → 45/42/38 events, 0.196/0.215/0.193, 12.51/10.53/9.75.
- Recent windows are contaminated by incidents and chase the drift; no K is close to static Phase 1 normal_only. No promotion. See docs/ONLINE_CALIBRATION.md, reports/online_calibration_validation.*.

### Topology-aware neighbour-context features — negative result

- Intra-site shared-network neighbour graph; 23 peer-context features = mean clipped |robust z| across neighbours for traffic/error/routing/resource signals (robust stats per site Phase1 normal). Per-site normal training (same settings) base 54 vs topology 77: 7 sites 120 events, 35/120 PR 0.2859 FP-min 5.89/day → 31/120 PR 0.2467 FP-min 6.73/day. Families: link 2→0/25, service 1→0/18, firewall 6→7/28, resource 24→23/32, routing 2→1/17.
- Site effects inconsistent (Wuhan PR 0.103→0.218 & FP-min 5.35→0.45 with same 3 events but resource-only; Nanjing +1 routing with worse PR/FP; Xian/Shanghai lost events). Naive mean-neighbour context rejected; future topology work needs edge/interface-specific, directional or lagged propagation features. See docs/TOPOLOGY_FEATURES.md, reports/topology_features_validation.*.

### Temporal-delta context features — negative result

- 23 per-device one-minute absolute delta-z features with per-site primary: 35→27/120 events, PR .2859→.2654, ROC .721→.684, FP-min 5.89→4.18; link 2→1/25, routing 2→0/17, service 1→0/18. Not promoted; see docs/TEMPORAL_FEATURES.md, reports/temporal_features_validation.*

### Signed peer-relative topology context (exploratory positive lead)

- Own robust z minus mean same-network-neighbour z for 23 signals (77 features vs 54 base) in per-site normal training: events 35→36/120, PR .2859→.3124, FP-min 5.89→4.96/day, firewall 6→8/28, but service 0/18, link 2/25, routing 1/17, ROC .721→.709. Shanghai 7→9 events; Wuhan 3→2. Modest post-hoc lead, no untouched site remains; not promoted. See docs/TOPOLOGY_FEATURES.md.

## Known failure modes
- Link delay/loss and firewall policy/rate-limit faults often show no distinctive host/interface/routing deviation within the selected threshold. NetFlow aggregates only partially address this: pooled link recall is 1/19 either way; the full block raises pooled firewall recall only to 1/9, and the Phase 2 duration-share link gain did not replicate on Phase 3.
- NetFlow aggregate features can change Isolation Forest ranking in both directions: on Phase 2 the full block lowered events 4/14 -> 3/14 and PR-AUC 0.268 -> 0.206; on Phase 3 it raised events 11/43 -> 13/43 and PR-AUC 0.2985 -> 0.3941 while cutting FP/day 4.23 -> 0.44.
- Cross-site zero-shot transfer is still weak for link faults: both frozen models catch 0/13 link incidents on four unseen sites and only 2/15 firewall incidents; candidate PR-AUC/FP advantages replicate at all four sites, but its event-recall edge is one incident and its RCA among detected events is lower. Frozen Chengdu percentile thresholds also produce higher false-alarm rates on new sites (candidate 4.11/day pooled vs 0.44/day on Chengdu Phase 3).
- **Site shift can break both models completely:** on the fifth site Wuhan, zero-shot alerts cover 99% of minutes (PR-AUC = base rate, precision 0.034), local calibration recovers only 2/20 events, and even site-local retraining gives only 3-4/20 with PR 0.10-0.15 and 4.6-5.5 FP/day. Target-site affine alignment + recalibration is exploratory-positive (candidate 5/20) but still far from usable. The model must not be presented as cross-site general.
- Very short incidents (about 1 minute) are easily missed after EMA smoothing.
- Resource faults dominate the experimental triage predictions; external triage accuracy equals the majority-class baseline.
- Small external samples (Phase 2: 14 incidents, 4 detected; Phase 3: 43 incidents, 11 baseline / 13 NetFlow detected) mean per-family and RCA estimates have high uncertainty.
- Upstream benchmark quality and licensing have not been independently audited.

## Ethical, privacy, and security notes
- Telemetry here comes from a research testbed benchmark; no production or personal data is processed.
- Do not deploy on real telemetry without privacy review, access control, and change-management approval.
- Explanations should be reviewed by a network engineer before remediation; false alerts can cause alert fatigue.

## Maintenance and reproducibility
- Random seeds fixed; pure Python/scikit-learn/pandas; unit tests run without downloading data.
- Regenerate all metrics with `python -m ntad.pipeline`; output `reports/metrics.json`, `reports/netflow_ablation.csv` and `artifacts/model.joblib`. Re-run the frozen holdout check with `python scripts/validate_holdout.py --train-phase 1 --test-phase 3 --site chengdu` (outputs `reports/phase3_holdout.json` and `reports/phase3_holdout_ablation.csv`). Use `--rebuild-features` to recompute the NetFlow aggregates from raw CSV.
- Fit the frozen NetFlow candidate with `python scripts/fit_netflow_candidate.py` and reproduce the zero-shot multi-site report with `python scripts/validate_multisite.py --sites guangzhou,nanjing,shenyang,xian --prefix multisite` (outputs `reports/multisite_validation.json`, `.csv`, `_summary.csv`, `_events.csv`).
- Reproduce the local percentile calibration study with `python scripts/calibrate_multisite.py --sites guangzhou,nanjing,shenyang,xian --prefix calibrated_multisite` (outputs `reports/calibrated_multisite_validation.json`, `.csv`, `_summary.csv`, `_events.csv`).
- Reproduce the alpha operating curve and bootstrap: `python scripts/operating_curve.py` (outputs `reports/operating_curve_multisite_validation.json` / `.csv`).
- Reproduce the per-site normal training check: `python scripts/train_site_local.py --sites guangzhou,nanjing,shenyang,xian,wuhan --prefix site_local_training` (outputs `reports/site_local_training_validation.*`).
- Reproduce the topology-aware feature experiment: `python scripts/evaluate_topology_features.py --sites guangzhou,nanjing,shenyang,xian,wuhan,beida,shanghai --prefix topology_features` (outputs `reports/topology_features_validation.*`).
- Reproduce the rolling online-calibration experiment: `python scripts/evaluate_online_calibration.py --sites guangzhou,nanjing,shenyang,xian,wuhan,beida,shanghai --ks 1,3,7 --prefix online_calibration` (outputs `reports/online_calibration_validation.*`).
- Reproduce the budgeted calibration experiment: `python scripts/evaluate_budgeted_calibration.py --sites guangzhou,nanjing,shenyang,xian,wuhan,beida,shanghai --budgets 5.0,15.0 --prefix budgeted_calibration` (outputs `reports/budgeted_calibration_validation.*`).
- Reproduce the Shanghai held-out check: `python scripts/validate_multisite.py --sites shanghai --prefix shanghai`; `python scripts/calibrate_multisite.py --sites shanghai --prefix shanghai_calibrated --zeroshot-report reports/shanghai_validation.json`; `python scripts/evaluate_feature_adaptation.py --sites shanghai --methods affine,quantile --prefix feature_adaptation_shanghai`.
- Reproduce the Beida held-out check: `python scripts/validate_multisite.py --sites beida --prefix beida`; `python scripts/calibrate_multisite.py --sites beida --prefix beida_calibrated --zeroshot-report reports/beida_validation.json`; `python scripts/evaluate_feature_adaptation.py --sites beida --methods affine,quantile --prefix feature_adaptation_beida` (outputs `reports/beida_*`, `reports/feature_adaptation_beida_validation*`).
- Reproduce domain-shift diagnostics: `python scripts/diagnose_domain_shift.py --site wuhan --compare-sites guangzhou,nanjing,shenyang,xian,wuhan` (outputs `reports/domain_shift_*`). Reproduce feature adaptation: `python scripts/evaluate_feature_adaptation.py --sites guangzhou,nanjing,shenyang,xian,wuhan --methods affine,quantile --prefix feature_adaptation` (outputs `reports/feature_adaptation_validation.*`; ~8-9 min).
- Docker: image builds and API smoke-tested 2026-12-28 after fixing NTAD_ROOT and pinning sklearn 1.9.1 (see docs/DEPLOYMENT_VERIFICATION.md).
- Version: 0.2.0 (pipeline); primary detector artifact remains conceptually v0.1. Any retraining with new phases/sites must repeat temporal or spatial holdout evaluation.
