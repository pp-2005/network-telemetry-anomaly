# Roadmap

## v0.1 — Research MVP (current, verified locally)
- [x] Reproducible download of Chengdu Phase 1 + Phase 2 and verified manifest sizes.
- [x] 54-feature multimodal pipeline (node, interface, routing).
- [x] Robust z baseline, per-device Isolation Forest with causal EMA, and experimental supervised detector.
- [x] Temporal holdout evaluation: PR-AUC, event recall, false alarms/day, latency, top-1/top-3 RCA, per-family recall.
- [x] Experimental fault-family triage with leave-one-event-out validation and external test.
- [x] FastAPI `/score` service, read-only dashboard, 11 unittest cases, report figures, Docker files, CI workflow.

## v0.2 — Close the link/firewall modality gap
- [ ] Aggregate NetFlow tables per router/interface/minute (bytes, packets, flow records, entropy of destination prefixes) in chunks.
- [ ] Add service-level KPIs if released (DNS/HTTP latency/error features) instead of relying on host counters.
- [ ] Quantify incremental PR-AUC and per-family recall from each modality (ablation).
- [ ] Tune an operating curve that targets a fixed false-alarm budget on a validation phase; report confidence intervals by bootstrap over incidents.

## v0.3 — Generalization and better RCA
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
- The current workspace is still inside OneDrive because sandbox relocation to `C:\MinGW` was denied; move the workspace through DSH settings when convenient.