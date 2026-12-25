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
- [ ] Tune an operating curve that targets a fixed false-alarm budget on a validation phase; report confidence intervals by bootstrap over incidents.

## v0.3 — Generalization and better RCA
- [ ] Prospectively validate the frozen primary vs the full NetFlow candidate across sites (first blocker before promoting NetFlow to primary).
- [ ] Repeat on additional sites (e.g. Shanghai/Wuhan) with leave-one-site-out evaluation.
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
- The duration-share link improvement (0/6 -> 1/6 on Phase 2) did not replicate on Phase 3 (1/13 either way); treat it as noise. The full NetFlow block's Phase 3 gain and pooled false-alarm reduction need multi-site validation before promotion; pooled firewall recall is still only 1/9.
