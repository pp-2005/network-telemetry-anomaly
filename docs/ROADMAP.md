# Roadmap

## v0.1 — Research MVP (current, verified locally)
- [x] Reproducible download of Chengdu Phase 1 + Phase 2 (+ Phase 3 confirmatory holdout) and verified manifest sizes.
- [x] 54-feature multimodal pipeline (node, interface, routing).
- [x] Robust z baseline, per-device Isolation Forest with causal EMA, and experimental supervised detector.
- [x] Temporal holdout evaluation: PR-AUC, event recall, false alarms/day, latency, top-1/top-3 RCA, per-family recall.
- [x] Experimental fault-family triage with leave-one-event-out validation and external test.
- [x] FastAPI `/score` service, read-only dashboard, 11 unittest cases, report figures, Docker files, CI workflow.

## v0.2 — NetFlow aggregate ablation + Phase 3 confirmation (done)
- [x] Aggregate NetFlow tables per router/interface/minute in chunks: 32 features (volume, interface/protocol/port mix, multi-record share, flow-duration shares) from 29.4M Phase 1 + 14.7M Phase 2 + 29.7M Phase 3 five-tuple-minute rows. See `docs/NETFLOW_ABLATION.md` and `docs/PHASE3_VALIDATION.md`.
- [ ] Add service-level KPIs if released (DNS/HTTP latency/error features) instead of relying on host counters.
- [x] Quantify incremental PR-AUC and per-family recall at the fixed operating point. Phase 2: full block 3/14 events, PR-AUC 0.2055, firewall 0/2; duration shares link 0/6 -> 1/6 but routing 1/2 -> 0/2. Phase 3 (43 events, frozen primary): full block 13/43 vs 11/43, PR-AUC 0.3941 vs 0.2985, firewall 1/7 vs 0/7, FP/day 0.44 vs 4.23; duration-share link gain did not replicate (1/13 either way). Pooled full block 16/57 vs 15/57, firewall 1/9 vs 0/9, FP/day 0.44 vs 3.26. Primary stays frozen v0.1; full block is v0.3 candidate.
- [x] Confirmatory holdout on untouched Phase 3 Chengdu with frozen primary + pre-specified ablation (`scripts/validate_holdout.py`; `reports/phase3_holdout.json`, `reports/phase3_holdout_ablation.csv`).
- [x] Operating curve over alpha 5e-4 -> 2e-2 + paired bootstrap over the 60 holdout incidents (5,000 resamples): candidate local-calibration recall edge not significant (+3.3 pp overall, 95% CI [0, +8.3] pp; firewall +6.7 pp CI [0, +20] pp). Link recall only starts at alpha 0.002 (1/13, FP 8.4-9.9/day) and useful link recall needs alpha 0.01-0.02 (30-50 FP/day). See `docs/OPERATING_CURVE.md`, `reports/operating_curve_multisite_validation*`, `scripts/operating_curve.py`.

## v0.3 — Generalization and better RCA
- [x] Zero-shot multi-site validation of frozen primary (54 feats) vs full NetFlow candidate (86 feats) on Guangzhou, Nanjing, Shenyang, Xian Phase 2 (362,860 device-minutes, 60 incidents, no target-site fitting). Candidate wins PR-AUC and FP/day at all four sites (pooled PR-AUC 0.254 -> 0.359, FP/day 11.54 -> 4.11, precision 0.304 -> 0.597), but pooled events 19 -> 20/60, firewall 2/15 both, link 0/13 both, and RCA among detected lower (75.0% vs 84.2%). See `docs/MULTISITE_VALIDATION.md`, `reports/multisite_validation*.csv/json`, `scripts/fit_netflow_candidate.py`, `scripts/validate_multisite.py`.
- [x] Per-site local percentile calibration with frozen forests (Phase 1 reference -> Phase 2 holdout). Normal-only reference: primary 22/60 events and 2.65 FP/day vs candidate 24/60, firewall 6/15 vs 5/15, PR-AUC 0.4165 vs 0.3868, FP 2.53 vs 2.65; link 0/13 both. Candidate remains preferred v0.3 candidate, not auto-promoted (Nanjing regresses, calibration uses Phase 1 incident labels for exclusion). See `docs/LOCAL_CALIBRATION.md`, `reports/calibrated_multisite_validation*`, `scripts/calibrate_multisite.py`.
- [ ] Contamination-robust calibration without calibration-period labels (or verified clean baseline window): label-free all-Phase-1 reference over-corrected to 11-13/60 recall; diagnose Nanjing (2/11 events, ~5.5 FP/day) and add link/firewall-specific features before promotion.
- [x] Fifth-site stress test Wuhan (90,651 Phase 2 device-minutes, 20 incidents incl. service): **both frozen models fail** — zero-shot alerts on ~99% of minutes (PR-AUC 0.0304 = 3.3% base rate, precision 0.034), local normal_only calibration gives only 2/20 events (candidate PR-AUC 0.2351, FP 0.45/day; primary 0.1406, 1.93/day; label_free 1/20). See `docs/WUHAN_VALIDATION.md`, `reports/wuhan_validation*`, `reports/wuhan_calibrated_validation*`. Cross-site generalization is not established.
- [x] Per-site normal training check (fresh 54/86-feature forests fitted on each site's own Phase 1 normal minutes; 5 sites, 80 events incl Wuhan): does **not** fix Wuhan (primary 3/20 PR 0.1034 FP 4.61/day; candidate 4/20 PR 0.1486 FP 5.50/day) and is not better than frozen+local calibration on the four sites (primary 22/60 PR 0.3775 FP 4.30/day; candidate 25/60 PR 0.4198 FP 3.12/day). Candidate still edges primary (all-5 29 vs 25/80; PR 0.3570 vs 0.3186; FP 3.59 vs 4.36). See `docs/SITE_LOCAL_TRAINING.md`, `scripts/train_site_local.py`, `reports/site_local_training_validation*`.
- [ ] Repeat on remaining Beida and Shanghai sites or leave-one-site-out training; diagnose why Wuhan stays weak even with per-site training (features/service/scale) and add domain adaptation.
- [ ] Add topology-aware features (neighbor deviations, propagation patterns) and compare against per-device models.
- [ ] Evaluate root-cause ranking with top-1/top-3 over all incidents, not only detected ones.
- [ ] Calibrate triage with more events or abstain when evidence is weak.

## v0.4 — Incident assistant (only after detection is trustworthy)
- [ ] RAG/LLM summary grounded in top signals, topology metadata and labelled runbooks, with citation faithfulness checks.
- [ ] Human-in-the-loop evaluation of alert explanations by network engineers.

## Open questions / caveats
- Upstream benchmark repository has no explicit LICENSE file; clarify terms before any redistribution or commercial use.
- Raw data is large (~6.8 GB extracted for Phase 1 training features); keep it outside cloud-synced folders and outside git.
- NetFlow duration timestamps (`first_seen`, `last_seen`) can fall outside the source minute bucket per the upstream data description; a real-time deployment must account for collector export delay.
- The duration-share link improvement (0/6 -> 1/6 on Phase 2) did not replicate on Phase 3 (1/13 either way); treat it as noise. Multi-site zero-shot validation confirms the full NetFlow block's ranking/false-alarm advantage at all four new sites but not event recall: link 0/13 for both, firewall 2/15 both, pooled events 20 vs 19/60. Local normal-only percentile calibration (Phase 1 reference, frozen forests) improves both (candidate 24/60, firewall 6/15, FP/day 2.53; primary 22/60, 5/15, 2.65) but still leaves link 0/13 and needs calibration-period labels; label-free all-Phase-1 calibration over-corrects (11-13/60). No automatic promotion.
- Bootstrap shows the candidate's 2-incident recall edge is not statistically significant; no threshold gives both useful link recall and acceptable FP/day. Exploratory label-free calibration attempts (naive trimming, parametric/GPD/log-GMM tail fits, Chengdu quantile transfer, per-role alpha correction) did not produce a usable alternative and were not promoted to reports.
- Fifth-site Wuhan shows the model can collapse to always-alert zero-shot (98.8-99.0% minutes, PR-AUC 0.0304 = base rate) and only 2/20 recall after local calibration. Always report alert rate and minute precision, not just event recall or FP episodes (continuous alert episodes can overlap events and hide false alarms).
- Site-local retraining does not rescue Wuhan (candidate 4/20, PR 0.1486, FP 5.50/day; primary 3/20, 0.1034, 4.61/day) and underperforms frozen+local calibration on the four sites (candidate 25/60 but FP 3.12 vs 2.53/day; primary same 22/60 but FP 4.30 vs 2.65/day). The remaining gap is feature/task difficulty, not only frozen-forest transfer.
