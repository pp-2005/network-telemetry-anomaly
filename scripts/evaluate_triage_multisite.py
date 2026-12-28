#!/usr/bin/env python3
"""Leave-one-site-out triage with selective abstention across 7 sites (120 events)."""
from __future__ import annotations
import json, sys, time
from datetime import datetime, timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT/"src"))
import joblib, numpy as np, pandas as pd
from sklearn.metrics import accuracy_score, f1_score, recall_score
from ntad import __version__
from ntad.config import ARTIFACTS_DIR, REPORTS_DIR
from ntad.labels import load_events
from ntad.multisite import canonicalize_devices, canonicalize_events
from ntad.pipeline import load_or_build_features
from ntad.triage import _new_classifier, event_deviation_matrix

def main():
    sites="guangzhou,nanjing,shenyang,xian,wuhan,beida,shanghai".split(",")
    b=joblib.load(ARTIFACTS_DIR/"model.joblib"); robust=b["robust"]; feats=robust.features
    Xs=[]; ys=[]; ss=[]
    for site in sites:
        df=canonicalize_devices(load_or_build_features(2,site),site,"chengdu"); ev=canonicalize_events(load_events(2,site),site,"chengdu")
        X=event_deviation_matrix(df,ev,robust); Xs.append(X); ys += [e.major for e in ev]; ss += [site]*len(ev)
    X=pd.concat(Xs,ignore_index=True); y=np.array(ys); site_arr=np.array(ss)
    preds=np.empty(len(y),dtype=object); conf=np.zeros(len(y))
    for site in sites:
        te=site_arr==site; tr=~te
        clf=_new_classifier().fit(X.loc[tr,feats], y[tr])
        proba=clf.predict_proba(X.loc[te,feats]); classes=clf.classes_
        preds[te]=classes[proba.argmax(axis=1)]; conf[te]=proba.max(axis=1)
    labels=sorted(set(y)); print("n events",len(y)); print("LOSO accuracy",accuracy_score(y,preds),"macro_f1",f1_score(y,preds,labels=labels,average="macro",zero_division=0)); print("per class recall",dict(zip(labels,recall_score(y,preds,labels=labels,average=None,zero_division=0))));
    print(pd.crosstab(pd.Series(y,name="true"),pd.Series(preds,name="pred")).to_string())
    rows=[]; thresholds=[0.0,0.4,0.5,0.6,0.7,0.8,0.9]
    for t in thresholds:
        keep=conf>=t; n=int(keep.sum()); acc=float(accuracy_score(y[keep],preds[keep])) if n else None; f1=float(f1_score(y[keep],preds[keep],labels=labels,average="macro",zero_division=0)) if n else None
        rows.append({"threshold":t,"coverage":n/len(y),"n_covered":n,"accuracy_covered":acc,"macro_f1_covered":f1})
        print(f"threshold {t:.1f} coverage {n}/{len(y)} acc {acc} macroF1 {f1}")
    # majority baseline in each held-out site's test fold
    maj=np.array([pd.Series(y[site_arr!=s]).mode()[0] for s in site_arr]); print("majority-from-train accuracy",accuracy_score(y,maj))
    out={"version":__version__,"generated_at":datetime.now(timezone.utc).isoformat(),"protocol":"ExtraTrees triage (same _new_classifier settings) trained on other 6 sites' Phase2 event deviation matrices (max |robust z| over 54 features, Chengdu-trained robust centers) and tested on held-out site; 7-site leave-one-site-out, 120 incidents. No detection filtering; abstention = max predicted probability below threshold.","n_events":len(y),"loso_accuracy":float(accuracy_score(y,preds)),"loso_macro_f1":float(f1_score(y,preds,labels=labels,average="macro",zero_division=0)),"per_class_recall":{k:float(v) for k,v in zip(labels,recall_score(y,preds,labels=labels,average=None,zero_division=0))},"majority_from_train_accuracy":float(accuracy_score(y,maj)),"abstention":rows,"predictions":[{"site":s,"true":t,"pred":p,"confidence":float(c)} for s,t,p,c in zip(site_arr,y,preds,conf)]}
    (REPORTS_DIR/"multisite_triage_validation.json").write_text(json.dumps(out,indent=2),encoding="utf-8"); pd.DataFrame(rows).to_csv(REPORTS_DIR/"multisite_triage_validation.csv",index=False)
if __name__=="__main__": main()
