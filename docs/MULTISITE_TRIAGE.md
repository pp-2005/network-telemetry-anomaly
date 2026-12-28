# Multisite triage and selective abstention (v0.4 addendum)

## Protocol

Event-level fault-family triage for all 7 non-Chengdu sites (120 incidents) using
the existing triage features: for each incident, max |robust z| over the 54
primary features across the event window, with robust centres/scales from the
Chengdu Phase 1 model. Leave-one-site-out: train ExtraTrees (same settings as
original triage; balanced classes, 400 trees, max depth 6) on 6 sites' events,
test the held-out site. No detection filtering.

## Results

- **LOSO accuracy 45.8%**, macro-F1 0.402 (majority-from-train baseline 26.7%).
- Per-class recall: firewall **10.7%**, link **4.0%**, resource 75.0%, routing
  70.6%, service 83.3%.
- The apparent service/routing recall comes with many false family predictions:
  true firewall is predicted as service 9 times and routing 8 times; true link
  spread across service(7)/firewall(7)/routing(6).
- Selective abstention by max predicted probability: threshold 0.4 keeps
  87/120 (72.5% coverage) with accuracy 48.3%; 0.5 -> 70/120, 45.7%; 0.7 ->
  13/120 (10.8% coverage) with 61.5% accuracy; 0.8 -> 6/120, 33.3%.
  Abstention does not give a useful high-coverage accuracy trade-off.

## Verdict

Multi-site triage is better than the majority baseline but still too weak for
operation; firewall/link are especially poor. No abstention threshold yields a
clear operational gain, and no promotion. Scripts: scripts/evaluate_triage_multisite.py;
reports: reports/multisite_triage_validation.json / .csv.
