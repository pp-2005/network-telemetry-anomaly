# Per-site normal training (v0.2 addendum)

## Question

After frozen Chengdu models failed on Wuhan (near-always-alert zero-shot; only
2/20 after local percentile calibration), does **retraining the same detectors
from scratch on each site's own Phase 1 normal minutes** fix the domain shift?

## Protocol

- For each site in Guangzhou, Nanjing, Shenyang, Xian and Wuhan: fit a fresh
  per-device Isolation Forest with the same settings used in v0.1
  (200 trees, `max_samples=4096`, `random_state=42`, EMA span 5,
  54 primary features / 86 full-NetFlow candidate features) on **that site's
  Phase 1 normal minutes only** (Phase 1 incident windows + 3-minute cooldown
  excluded). Percentile references come from the same site-local training-normal
  scores. Threshold remains alpha 5e-4 / 0.9995.
- Evaluate on the same site's untouched Phase 2 holdout. Device IDs are mapped
  by role to Chengdu names only for shared code; every forest and percentile
  reference is local to the site.
- Reproduce: `python scripts/train_site_local.py --sites guangzhou,nanjing,shenyang,xian,wuhan --prefix site_local_training`.
  Outputs: `reports/site_local_training_validation.json`, `.csv`,
  `_events.csv`.
- No Phase 2 labels, no cross-site weight sharing, no hyper-parameter change.

## Per-site Phase 2 results (locally retrained)

| Site | Model | PR-AUC | Events | Firewall | Link | Resource | Routing | Service | FP/day | Min precision |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Guangzhou (19) | Primary | 0.3703 | 7/19 | 1/3 | 0/3 | 6/6 | 0/7 | - | 3.41 | 0.745 |
| Guangzhou (19) | NetFlow candidate | **0.4078** | **8/19** | 1/3 | 0/3 | 6/6 | **1/7** | - | **2.37** | **0.796** |
| Nanjing (11) | Primary | **0.2442** | 2/11 | 0/3 | 0/3 | 2/4 | 0/1 | - | 3.94 | 0.423 |
| Nanjing (11) | NetFlow candidate | 0.2313 | 2/11 | 0/3 | 0/3 | 2/4 | 0/1 | - | **2.77** | **0.446** |
| Shenyang (16) | Primary | 0.3475 | 8/16 | 4/5 | 0/4 | 4/4 | 0/3 | - | 7.19 | 0.514 |
| Shenyang (16) | NetFlow candidate | **0.4079** | 8/16 | 4/5 | 0/4 | 4/4 | 0/3 | - | **3.81** | **0.628** |
| Xian (14) | Primary | 0.5249 | 5/14 | 0/4 | 0/3 | 5/5 | 0/2 | - | **2.65** | 0.774 |
| Xian (14) | NetFlow candidate | **0.5856** | **7/14** | **1/4** | 0/3 | 5/5 | **1/2** | - | 3.53 | 0.755 |
| **Wuhan (20)** | **Primary** | 0.1034 | **3/20** | 0/7 | **1/4** | 1/3 | **1/2** | 0/4 | 4.61 | 0.308 |
| **Wuhan (20)** | **NetFlow candidate** | **0.1486** | **4/20** | **1/7** | **1/4** | 1/3 | **1/2** | 0/4 | 5.50 | 0.391 |

### Pooled

| Scope | Model | PR-AUC | Events | Firewall | Link | Resource | Routing | Service | FP/day | Min precision |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 4 original sites (60) | Primary | 0.3775 | 22/60 | 5/15 | 0/13 | 17/19 | 0/13 | - | 4.30 | 0.637 |
| 4 original sites (60) | NetFlow candidate | **0.4198** | **25/60** | **6/15** | 0/13 | 17/19 | **2/13** | - | **3.12** | **0.692** |
| All 5 sites (80) | Primary | 0.3186 | 25/80 | 5/22 | 1/17 | 18/22 | 1/15 | 0/4 | 4.36 | 0.606 |
| All 5 sites (80) | NetFlow candidate | **0.3570** | **29/80** | **7/22** | 1/17 | 18/22 | **3/15** | 0/4 | **3.59** | **0.645** |

All five folds used fresh forests (~21-24 s per model/site fit).

## Comparison with frozen + local percentile calibration

| Scope / protocol | Model | PR-AUC | Events | FP/day |
|---|---|---:|---:|---:|
| 4 sites, frozen + local normal_only calibration | Primary | **0.3868** | 22/60 | **2.65** |
| 4 sites, frozen + local normal_only calibration | NetFlow candidate | 0.4165 | 24/60 | **2.53** |
| 4 sites, per-site normal training | Primary | 0.3775 | 22/60 | 4.30 |
| 4 sites, per-site normal training | NetFlow candidate | **0.4198** | **25/60** | 3.12 |
| Wuhan, frozen + local normal_only calibration | Primary | 0.1406 | 2/20 | 1.93 |
| Wuhan, frozen + local normal_only calibration | NetFlow candidate | **0.2351** | 2/20 | **0.45** |
| Wuhan, per-site normal training | Primary | 0.1034 | **3/20** | 4.61 |
| Wuhan, per-site normal training | NetFlow candidate | 0.1486 | **4/20** | 5.50 |

## Findings

1. **Site-local retraining does not fix Wuhan.** Recall rises slightly from 2 to
   3/20 (primary) and 2 to 4/20 (candidate), but PR-AUC is still only 0.103 /
   0.149 and FP/day worsens to 4.61 / 5.50. Both remain unusable. The problem is
   not only frozen-forest threshold transfer; the current device-minute
   features/model also fail to rank Wuhan incidents usefully.
2. **On the four original sites, local percentile calibration with frozen
   forests is generally better than retraining.** Primary events are the same
   (22/60) but FP/day rises 2.65 -> 4.30; candidate gains one event (24 -> 25)
   at higher FP/day (2.53 -> 3.12) and similar PR-AUC. Retraining adds variance
   and loses the large-sample Chengdu normal reference.
3. **Candidate still has a consistent edge under site-local training** (all 5:
   29 vs 25 events, PR-AUC 0.357 vs 0.319, FP 3.59 vs 4.36; firewall 7 vs 5/22,
   routing 3 vs 1/15; link/service poor for both). But no service events are
   detected and link recall is only 1/17 on all-five pooled.
4. **No promotion / no cross-site claim.** Frozen 54-feature primary remains the
   default; candidate remains the preferred v0.3 candidate. Wuhan requires
   domain diagnosis and likely different features (e.g. service/topology or
   site-normalized inputs), not just more training.
