# Rolling recent-normal (online) calibration (v0.4 addendum)

## Question

Phase 1 normal calibration is stale under temporal/site shift (budgeted
thresholds still miss the Phase 2 budget). Does rebuilding the per-device
percentile reference from a **rolling recent window of Phase 2 scores without
labels** adapt to drift and recover a reliable operating point?

## Protocol

- Frozen Chengdu forests; raw feature space (no feature alignment here).
- For each Phase 2 day d, each device's percentile reference is the sorted
  smoothed scores from the **previous K days of Phase 2** (all minutes, no
  labels). Day 0 uses the last K days of Phase 1 **normal_only** as initial
  reference. K in {1, 3, 7} days.
- Device percentile from that rolling reference; site score = max device
  percentile; fixed alpha 5e-4 threshold. Compare against the static Phase 1
  normal_only reference on the same 7 sites (120 incidents).
- No Phase 2 label is used to build references (labels only evaluate).
- Exploratory: all sites have already been used in method selection; no
  untouched site remains.
- Code: scripts/evaluate_online_calibration.py; outputs:
  reports/online_calibration_validation.json and .csv (~736 s for 7 sites).

## Pooled results — all 7 sites (120 incidents)

| Method | Model | Events | Recall | PR-AUC | FP minutes/day | 
|---|---|---:|---:|---:|---:|
| Static Phase 1 normal_only | Primary | 33/120 | 27.5% | **0.2715** | **4.16** |
| Rolling 1 day | Primary | 45/120 | 37.5% | 0.1963 | 12.51 |
| Rolling 3 days | Primary | 42/120 | 35.0% | 0.2152 | 10.53 |
| Rolling 7 days | Primary | 38/120 | 31.7% | 0.1931 | 9.75 |
| Static Phase 1 normal_only | Candidate | 35/120 | 29.2% | **0.3097** | **3.65** |
| Rolling 1 day | Candidate | 51/120 | 42.5% | 0.2239 | 12.58 |
| Rolling 3 days | Candidate | 49/120 | 40.8% | 0.2426 | 10.78 |
| Rolling 7 days | Candidate | 44/120 | 36.7% | 0.2199 | 9.96 |

## Four original sites (60 incidents)

| Method | Primary events / PR / FPmin/day | Candidate events / PR / FPmin/day |
|---|---|---|
| Static Phase 1 normal_only | 22/60, 0.3868, 4.45 | 24/60, 0.4165, 4.34 |
| Rolling 1 day | 27/60, 0.2818, 8.38 | 29/60, 0.3015, 8.08 |
| Rolling 3 days | 25/60, 0.3215, 7.16 | 28/60, 0.3345, 7.20 |
| Rolling 7 days | 22/60, 0.2764, 7.20 | 23/60, 0.2889, 7.20 |

## Wuhan / Beida / Shanghai (candidate)

| Site (events) | Static normal_only | Rolling 1d | Rolling 3d | Rolling 7d |
|---|---|---|---|---|
| Wuhan (20) | 2/20, PR .2351, 0.30 min/day | 8/20, .2175, 14.57 | 7/20, .1971, 13.38 | 7/20, .1970, 13.08 |
| Beida (17) | 3/17, .1708, 4.31 | 3/17, .1026, 16.79 | 3/17, .1295, 11.44 | 3/17, .1354, 9.36 |
| Shanghai (23) | 6/23, .2740, 3.57 | 11/23, .1943, 24.57 | 11/23, .1935, 22.04 | 11/23, .1825, 18.61 |

## Findings

1. **Rolling recent-normal calibration does NOT work.** It raises event recall
   (candidate 35 -> 51/120 at K=1 day) but makes ranking worse (PR-AUC
   0.3097 -> 0.2239) and multiplies false-alarm minutes (3.65 -> 12.58/day).
   The same pattern holds for primary. No K in {1,3,7} is close to the static
   Phase 1 normal_only reference on precision/PR.
2. **Why:** a short trailing window is itself contaminated by incident
   minutes and adapts to the changing baseline, so anomalies become the new
   normal tail. More frequent recalibration creates more false alarms, not a
   controlled budget. Supervised labels are needed for a clean normal-only
   reference; a label-free recent window is not a substitute.
3. **Per-site:** Wuhan recall rises from 2 to 7-8/20 but FP minutes jump to
   13-15/day and PR drops; Beida stays at 3/17 with much higher FP; Shanghai
   rises to 11/23 but PR drops from 0.274 to ~0.19 and FP minutes to 18-25/day.
4. **No promotion.** Static local normal_only remains the reference method;
   the frozen primary stays the default. This negative result closes the
   "just recalibrate on recent phase data" idea; next directions are
   topology-aware features and better link/service/routing detection.

## Reproduce

    $env:PYTHONPATH='src'
    python scripts/evaluate_online_calibration.py --sites guangzhou,nanjing,shenyang,xian,wuhan,beida,shanghai --ks 1,3,7 --prefix online_calibration
