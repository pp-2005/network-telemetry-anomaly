#!/usr/bin/env python3
"""Ensemble: frozen NetFlow candidate + affine/localcal vs per-site signed-lag peer primary."""
from __future__ import annotations
import json, sys, time
from datetime import datetime, timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT/"src"))
import joblib, numpy as np, pandas as pd
from ntad import __version__
from ntad.adaptation import AffineAlignment
from ntad.calibration import baseline_normal_mask, fit_local_reference, score_with_local_reference
from ntad.config import ARTIFACTS_DIR, REPORTS_DIR
from ntad.detectors import IsolationForestDetector, fit_robust_stats
from ntad.evaluation import evaluate_scores
from ntad.labels import load_events
from ntad.multisite import canonicalize_devices, canonicalize_events, pooled_evaluation_metrics
from ntad.pipeline import IF_EMA_SPAN, POST_COOLDOWN_MIN, PRIMARY_ALPHA, load_or_build_features
from ntad.topology import TOPOLOGY_SIGNAL_FEATURES, default_links_path, make_lagged_peer_relative, site_neighbor_map


def flat(model, site, m):
    row={"model":model,"site":site,"n_events":int(m["n_events"]),"events_detected":int(m["events_detected"]),"event_recall":round(float(m["event_recall"]),4),"pr_auc":round(float(m["pr_auc"]),4),"roc_auc":round(float(m["roc_auc"]),4),"false_alarms_per_day":round(float(m["false_alarms_per_day"]),2),"fp_minutes_per_day":round(float(m["fp_minutes"])/(float(m["normal_hours"])/24.0),2),"minute_precision":round(float(m["minute_precision"]),3),"minute_recall":round(float(m["minute_recall"]),3)}
    for major in ("link","firewall","resource","routing","service"):
        row[f"{major}_detected"]=int(m["per_major"].get(major,{}).get("detected",0)); row[f"{major}_n"]=int(m["per_major"].get(major,{}).get("n",0))
    return row


def eval_site_series(s, ev, thr):
    frame=pd.DataFrame({"archive":"ens","timestamp":s.index,"device":"ensemble","node_type":"ensemble","device_percentile":s.to_numpy(float)})
    return evaluate_scores(frame, ev, thr, cooldown_min=POST_COOLDOWN_MIN)


def main():
    sites="guangzhou,nanjing,shenyang,xian,wuhan,beida,shanghai".split(","); t0=time.time()
    cb=joblib.load(ARTIFACTS_DIR/"model_netflow_candidate.joblib"); pb=joblib.load(ARTIFACTS_DIR/"model.joblib")
    det_aff=cb["detector"]; det_prio=pb["detector"]; allfeats=list(cb["features"]); pfeats=list(pb["features"])
    links=pd.read_csv(default_links_path(ROOT)); rows=[]; results={}; evs={}
    for site in sites:
        cal=canonicalize_devices(load_or_build_features(1,site),site,"chengdu"); test=canonicalize_devices(load_or_build_features(2,site),site,"chengdu")
        ce=canonicalize_events(load_events(1,site),site,"chengdu"); te=canonicalize_events(load_events(2,site),site,"chengdu"); evs[site]=te
        nm=baseline_normal_mask(cal,ce,POST_COOLDOWN_MIN)
        # candidate affine+localcal
        aa=AffineAlignment(allfeats).fit(cal, nm, cal, nm); ca=aa.transform(cal); ta=aa.transform(test)
        ref=fit_local_reference(det_aff, ca, mode="normal_only", events=ce, cooldown_min=POST_COOLDOWN_MIN)
        aff_scored=score_with_local_reference(det_aff, ta, ref)
        # signed-lag peer relative primary (per-site trained)
        centers,scales=fit_robust_stats(cal,TOPOLOGY_SIGNAL_FEATURES,nm); nbr=site_neighbor_map(site,links)
        calctx=make_lagged_peer_relative(cal,centers,scales,nbr); testctx=make_lagged_peer_relative(test,centers,scales,nbr)
        ctxnames=list(calctx.columns); feats_topo=pfeats+ctxnames
        cal_t=cal.copy(); cal_t[ctxnames]=calctx; test_t=test.copy(); test_t[ctxnames]=testctx
        det_topo=IsolationForestDetector(feats_topo,ema_span=IF_EMA_SPAN,random_state=42).fit(cal_t,nm)
        topo_scored=det_topo.score_frame(test_t)
        s_aff=aff_scored.groupby("timestamp",observed=True)["device_percentile"].max().sort_index()
        s_topo=topo_scored.groupby("timestamp",observed=True)["device_percentile"].max().sort_index()
        thr=1.0-PRIMARY_ALPHA
        methods={
            "candidate_affine_localcal": evaluate_scores(aff_scored,te,thr,cooldown_min=POST_COOLDOWN_MIN),
            "topology_signed_lag_primary": evaluate_scores(topo_scored,te,thr,cooldown_min=POST_COOLDOWN_MIN),
            "ensemble_or": eval_site_series(pd.concat([s_aff,s_topo],axis=1).max(axis=1), te, thr),
            "ensemble_and": eval_site_series(pd.concat([s_aff,s_topo],axis=1).min(axis=1), te, thr),
        }
        for name,res in methods.items():
            results.setdefault(name,{})[site]=res; rows.append(flat(name,site,res["metrics"])); m=res["metrics"]
            print(f"[ens] {site:10s} {name:30s} events={m['events_detected']}/{m['n_events']} PR={m['pr_auc']:.4f} FPmin/d={m['fp_minutes']/(m['normal_hours']/24):.2f}",flush=True)
    for name,per in results.items():
        pm=pooled_evaluation_metrics(per,evs,cooldown_min=POST_COOLDOWN_MIN); rows.append(flat(name,"POOLED_all_7_sites",pm))
        print(f"[ens] POOLED {name:30s} events={pm['events_detected']}/{pm['n_events']} PR={pm['pr_auc']:.4f} FPmin/d={pm['fp_minutes']/(pm['normal_hours']/24):.2f} fam={ {k:v['detected'] for k,v in pm['per_major'].items()} }",flush=True)
    (REPORTS_DIR/"ensemble_validation.json").write_text(json.dumps({"version":__version__,"generated_at":datetime.now(timezone.utc).isoformat(),"protocol":"All 7 sites, alpha5e-4. candidate_affine_localcal: frozen candidate + affine alignment + local percentile calibration. topology_signed_lag_primary: per-site trained 54-primary + 23 ctx_peer_relz_lag1 features. ensemble_or: site alert if max of the two alpha-calibrated site percentile scores >=.9995. ensemble_and: min of scores >=.9995 (both must alert).","pooled":{k:pooled_evaluation_metrics(v,evs,cooldown_min=POST_COOLDOWN_MIN) for k,v in results.items()}},indent=2),encoding="utf-8")
    pd.DataFrame(rows).to_csv(REPORTS_DIR/"ensemble_validation.csv",index=False); print("done",time.time()-t0)
if __name__=="__main__": main()
