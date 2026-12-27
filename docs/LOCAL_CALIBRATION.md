# Per-site local calibration (v0.2 addendum)

## Question

After zero-shot multi-site validation showed elevated false alarms on unseen
sites, can **per-site percentile calibration using a local Phase 1 calibration
window** fix threshold portability without refitting the frozen forests — and
does the full-NetFlow candidate hold its edge over the frozen primary?

## Protocol

- Models: same frozen bundles from the zero-shot study — primary 54 features
  (`artifacts/model.joblib`) and full-NetFlow candidate 86 features
  (`artifacts/model_netflow_candidate.joblib`), both fitted only on Chengdu
  Phase 1 normal minutes. **No forest retraining or feature changes.**
- Target sites: Guangzhou, Nanjing, Shenyang, Xian.
  - Calibration window: each site's **Phase 1** (2026-08-19 04:00 -> 2026-09-02
    04:00 UTC): 181,414 / 181,424 / 181,372 / 181,352 device-minutes; 35 / 30 /
    23 / 31 labelled incidents respectively.
  - Holdout: each site's **Phase 2** (2026-09-17 04:00 -> 2026-09-24 04:00 UTC),
    362,860 device-minutes and 60 incidents. Phase 2 labels are used only for
    evaluation.
- For each site/model, compute causal-EMA(5) anomaly scores on both phases.
  Replace only the per-device empirical percentile reference (Chengdu Phase 1
  normal scores in v0.1) with sorted scores from the target site's own Phase 1
  calibration window; apply that mapping to Phase 2 with the unchanged
  threshold 0.9995 (alpha = 5e-4).
- Two calibration-reference modes:
  - **normal_only:** exclude the site's Phase 1 labelled incident windows plus
    the 3-minute recovery cooldown from the reference distribution. Labels are
    used only to remove calibration-period incidents; the Phase 2 holdout is
    untouched.
  - **label_free:** use every Phase 1 minute as reference; no target labels at
    any point. This is the deployment-realistic baseline when a verified clean
    calibration window is not available.
- Reproduce:
  ```powershell
  $env:PYTHONPATH='src'
  python scripts/calibrate_multisite.py --sites guangzhou,nanjing,shenyang,xian --prefix calibrated_multisite
  ```
  Outputs: `reports/calibrated_multisite_validation.json`, `.csv`,
  `_summary.csv`, `_events.csv`. Requires the Phase 1 and Phase 2 feature
  caches for the four sites.

## Pooled results across four sites (60 incidents, Phase 2 holdout)

| Calibration | Model | PR-AUC | Events | Firewall | Link | Resource | Routing | FP/day | Min precision | Min recall | Top-1 RCA (detected) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| none (zero-shot) | Primary | 0.2537 | 19/60 | 2/15 | 0/13 | 16/19 | 1/13 | 11.54 | 0.304 | 0.295 | 84.2% |
| none (zero-shot) | NetFlow candidate | 0.3587 | 20/60 | 2/15 | 0/13 | 16/19 | 2/13 | 4.11 | 0.597 | 0.309 | 75.0% |
| local normal_only | Primary | 0.3868 | 22/60 | 5/15 | 0/13 | 17/19 | 0/13 | 2.65 | 0.724 | 0.335 | 90.9% |
| **local normal_only** | **NetFlow candidate** | **0.4165** | **24/60** | **6/15** | 0/13 | 17/19 | 1/13 | **2.53** | **0.741** | **0.357** | 87.5% |
| local label_free | Primary | 0.3349 | 11/60 | 0/15 | 0/13 | 11/19 | 0/13 | 0.40 | 0.800 | 0.152 | 90.9% |
| local label_free | NetFlow candidate | 0.3746 | 13/60 | 1/15 | 0/13 | 11/19 | 1/13 | 0.37 | 0.813 | 0.161 | 76.9% |

### Per-site results with local normal_only calibration

| Site | Model | PR-AUC | Events | Firewall | Resource | Routing | FP/day | Min precision | Min recall |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Guangzhou (19) | Primary | 0.4138 | 7/19 | 1/3 | 6/6 | 0/7 | 1.48 | 0.862 | 0.353 |
| Guangzhou (19) | NetFlow candidate | **0.4430** | **8/19** | 1/3 | 6/6 | **1/7** | **0.89** | **0.894** | **0.372** |
| Nanjing (11) | Primary | **0.2294** | 2/11 | 0/3 | 2/4 | 0/1 | **5.40** | **0.344** | 0.189 |
| Nanjing (11) | NetFlow candidate | 0.2173 | 2/11 | 0/3 | 2/4 | 0/1 | 5.54 | 0.340 | 0.189 |
| Shenyang (16) | Primary | 0.3637 | 8/16 | 4/5 | 4/4 | 0/3 | 2.20 | 0.739 | 0.321 |
| Shenyang (16) | NetFlow candidate | **0.3649** | 8/16 | 4/5 | 4/4 | 0/3 | 2.20 | 0.739 | 0.321 |
| Xian (14) | Primary | 0.5058 | 5/14 | 0/4 | 5/5 | 0/2 | 1.47 | 0.867 | 0.430 |
| Xian (14) | NetFlow candidate | **0.6054** | **6/14** | **1/4** | 5/5 | 0/2 | 1.47 | **0.881** | **0.492** |

Event-level difference between locally calibrated primary and candidate: the
candidate adds **Guangzhou routing `wrong_default_route`** (`..._75`, 2.35 min,
top `cr-2`, root `fw`, top-1 RCA wrong) and **Xian firewall `port_block`**
(`..._70`, 2.62 min, top `cr-2`, root `fw`, top-1 RCA wrong); no events are
lost on any site. Pooled: +2 events, +1 firewall, +1 routing, same resource and
link, PR-AUC +0.030, FP/day 2.65 -> 2.53, minute precision +0.017.

## Findings

1. **Local normal-only percentile calibration fixes most of the zero-shot
   threshold shift for both models.** Primary: events 19 -> 22/60, firewall
   2 -> 5/15, FP/day 11.54 -> 2.65, PR-AUC 0.254 -> 0.387. Candidate: events
   20 -> 24/60, firewall 2 -> 6/15, FP/day 4.11 -> 2.53, PR-AUC 0.359 -> 0.417.
   Resource recall also rises (16 -> 17/19); routing drops by one for primary
   (1 -> 0/13) and one for candidate (2 -> 1/13). Link remains **0/13** for both.
2. **The candidate now has a small but consistent edge over the primary under
   the same local calibration.** It detects 24 vs 22 events, firewall 6 vs 5/15,
   routing 1 vs 0/13, same resource 17/19 and link 0/13; PR-AUC 0.4165 vs
   0.3868, FP/day 2.53 vs 2.65, minute precision 0.741 vs 0.724, minute recall
   0.357 vs 0.335. It wins events/PR-AUC at Guangzhou and Xian, ties Shenyang,
   and is only slightly behind at Nanjing on PR-AUC/FP. Its top-1 RCA among
   detected events is slightly lower (87.5% vs 90.9%).
3. **Label-free calibration using every Phase 1 minute is too conservative.**
   It drives FP/day near zero (0.40 / 0.37) but recall collapses (11/60 primary,
   13/60 candidate) because incident anomaly scores contaminate the Phase 1
   reference tail. It is not a viable label-free deployment path; a verified
   clean baseline window or contamination-robust tail calibration is required.
4. **Nanjing remains an outlier site.** Local normal-only gives only 2/11 events
   and 5.4-5.5 FP/day for both models (worse than zero-shot's 6/11 for primary,
   4/11 for candidate). Per-site threshold transfer is not uniformly solved;
   site-specific traffic patterns or score drift need diagnosis.
5. **Decision:** local normal-only calibration is the strongest protocol so far
   and confirms the full-NetFlow candidate as the **preferred v0.3 candidate**
   (small consistent pooled and per-site edge, higher PR/precision/recall, lower
   FP). It is still **not automatically promoted**: link recall is zero for both,
   firewall recall is only 6/15, Nanjing regresses, and normal_only uses
   calibration-period incident labels to exclude windows. Keep the frozen
   54-feature bundle as deployed default; next work is contamination-robust
   calibration without calibration labels (or a verified clean baseline window),
   Nanjing diagnosis, and link/firewall-specific features.

## Fifth-site note (Wuhan)

Wuhan (Phase 2: 90,651 device-minutes, 20 incidents) breaks both frozen models:
zero-shot alerts cover 98.8-99.0% of minutes (PR-AUC 0.0304 = base rate), and
local normal_only calibration leaves only 2/20 events for both (candidate
PR-AUC 0.2351 / FP 0.45/day; primary 0.1406 / 1.93/day; label_free 1/20).
Per-site percentile calibration is necessary but not sufficient under strong
domain shift. Full report: [WUHAN_VALIDATION.md](WUHAN_VALIDATION.md).
