#!/usr/bin/env python3
"""Reference recency: local percentile reference from only the last K days of Phase 1 normal."""
from __future__ import annotations
import json, sys, time
from datetime import datetime, timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT/"src"))
import joblib, numpy as np, pandas as pd
from ntad import __version__
from ntad.calibration import baseline_normal_mask
from ntad.config import ARTIFACTS_DIR, REPORTS_DIR
from ntad.evaluation import evaluate_scores
from ntad.labels import load_events
from ntad.multisite import canonicalize_devices, canonicalize_events, pooled_evaluation_metrics
from ntad.pipeline import POST_COOLDOWN_MIN, PRIMARY_ALPHA, load_or_build_features


def flat(model, method, site, m):
    row={"model":model,"method":method,"site":site,"n_events":int(m["n_events"]),"events_detected":int(m["events_detected"]),"pr_auc":round(float(m["pr_auc"]),4),"roc_auc":round(float(m["roc_auc"]),4),"fp_minutes_per_day":round(float(m["fp_minutes"])/(float(m["normal_hours"])/24),2),"false_alarms_per_day":round(float(m["false_alarms_per_day"]),2),"minute_precision":round(float(m["minute_precision"]),3)}
    for maj in ("link","firewall","resource","routing","service"):
        row[f"{maj}_detected"]=int(m["per_major"].get(maj,{}).get("detected",0)); row[f"{maj}_n"]=int(m["per_major"].get(maj,{}).get("n",0))
    return row

def main():
    sites="guangzhou,nanjing,shenyang,xian,wuhan,beida,shanghai".split(","); ks=[1,3,7]
    b=joblib.load(ARTIFACTS_DIR/"model.joblib"); c=joblib.load(ARTIFACTS_DIR/"model_netflow_candidate.joblib"); bundles={"primary":b,"netflow_candidate":c}
    t0=time.time(); rows=[]; results={}; evs={}
    for site in sites:
        cal=canonicalize_devices(load_or_build_features(1,site),site,"chengdu"); test=canonicalize_devices(load_or_build_features(2,site),site,"chengdu")
        ce=canonicalize_events(load_events(1,site),site,"chengdu"); te=canonicalize_events(load_events(2,site),site,"chengdu"); evs[site]=te
        nm=baseline_normal_mask(cal,ce,POST_COOLDOWN_MIN).to_numpy(); end=cal.timestamp.max()
        for key,bun in bundles.items():
            det=bun["detector"]; _,smcal=det.score_parts(cal); _,smte=det.score_parts(test)
            for K in ["full"]+ks:
                if K=="full": sel=nm
                else: sel=nm & (cal.timestamp.to_numpy()>=np.datetime64(end-pd.Timedelta(days=int(K))))
                pct=np.zeros(len(test))
                for dev,idx in test.groupby("device",observed=True).groups.items():
                    m=sel & (cal.device.to_numpy()==dev)
                    arr=np.sort(smcal.to_numpy()[m]); vals=smte.loc[idx].to_numpy()
                    pct[test.index.get_indexer(idx)]=np.searchsorted(arr,vals,side="right")/max(len(arr),1)
                scored=test[["archive","timestamp","device","node_type"]].copy(); scored["device_percentile"]=pct
                res=evaluate_scores(scored,te,1.0-PRIMARY_ALPHA,cooldown_min=POST_COOLDOWN_MIN); m=res["metrics"]
                meth="full_phase1_normal_only" if K=="full" else f"last_{K}_days_normal_only"
                rows.append(flat(key,meth,site,m)); results.setdefault((key,meth),{})[site]=res
                print(f"[recent] {site:10s} {meth:24s} {key:17s} events={m['events_detected']}/{m['n_events']} PR={m['pr_auc']:.4f} FPmin/d={m['fp_minutes']/(m['normal_hours']/24):.2f}",flush=True)
    pooled={}
    for (key,meth),per in results.items():
        pm=pooled_evaluation_metrics(per,evs,cooldown_min=POST_COOLDOWN_MIN); pooled.setdefault(key,{})[meth]=pm; rows.append(flat(key,meth,"POOLED_all_7_sites",pm))
        print(f"[recent] POOLED {meth:24s} {key:17s} events={pm['events_detected']}/{pm['n_events']} PR={pm['pr_auc']:.4f} FPmin/d={pm['fp_minutes']/(pm['normal_hours']/24):.2f}",flush=True)
    payload={"version":__version__,"generated_at":datetime.now(timezone.utc).isoformat(),"protocol":"Frozen forests; local percentile reference from Phase1 normal_only using only the last K days (cutoff = Phase1 max timestamp - K days) vs full Phase1 normal_only; alpha 5e-4; evaluator on Phase2. Phase2 labels never used in reference.","sites":sites,"ks":ks,"pooled":pooled}
    (REPORTS_DIR/"recent_phase1_reference_validation.json").write_text(json.dumps(payload,indent=2),encoding="utf-8")
    pd.DataFrame(rows).to_csv(REPORTS_DIR/"recent_phase1_reference_validation.csv",index=False)
    print("done", time.time()-t0)
if __name__=="__main__": main()
