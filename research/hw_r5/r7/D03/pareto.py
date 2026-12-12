"""Finite post-run diagnostic selection, never a physical admission or default.
Consumes A01 measurements; caller binds each to actual accepted source/receipt.
Missing evidence is explicit HOLD. No GPU, planner, runner, or formal authority.
"""
import math
from statistics import median
from measurement import real,nat

def need(ok,msg):
    if not ok:raise ValueError(msg)

def sha(v):
    return isinstance(v,str) and len(v)==64 and all(c in "0123456789abcdef" for c in v)

def aligned_tail(a,b,n):
    need(len(a)==len(b)==n,"aligned frame extent")
    bad=[];worst=0.
    for i,(x,y) in enumerate(zip(a,b)):
        for v in (x,y):
            if v is not None:real(v,"frame PSNR")
        if x is None:
            if y is not None:bad.append(i)
        elif y is not None:
            loss=max(0.,x-y);worst=max(worst,loss)
            if loss>2.:bad.append(i)
    return dict(worst_finite_loss_db=worst,new_over_2db_frames=bad,pass_tail=not bad)

def compare(a,b,*,a_tail=None,b_tail=None,steady_a=None,steady_b=None):
    for r in (a,b):
        need(r["schema"]=="r7.measurement.v1" and r["formal_authority"] is False,"measurement scope")
        need(all(sha(r[k]) for k in ("source_sha256","source_receipt_sha256","ivf_sha256","recon_sha256")),"measurement identity")
        nat(r["frames"],"frames",True);nat(r["payload_bytes"],"payload",True)
        real(r["y_psnr"],"PSNR")
        need(real(r["service_fps"],"service")>0 and real(r["encode_fps"],"encode")>=r["service_fps"],"timing")
    n=a["frames"]
    need(a["source_sha256"]==b["source_sha256"] and n==b["frames"] and a["source_receipt_sha256"]!=b["source_receipt_sha256"],"matched distinct receipts")
    exact=all(a[k]==b[k] for k in ("ivf_sha256","recon_sha256","payload_bytes","y_psnr"))
    tail=None
    if a_tail is not None and b_tail is not None:
        tail=aligned_tail(a_tail,b_tail,n)
        need(not exact or a_tail==b_tail,"exact reconstruction tail disagreement")
    steady=None
    if steady_a is not None and steady_b is not None:
        need(real(steady_a,"steady baseline")>0 and real(steady_b,"steady candidate")>0,"steady positive")
        steady=steady_b/steady_a
    return dict(source=a["source_sha256"],frames=n,baseline_receipt=a["source_receipt_sha256"],candidate_receipt=b["source_receipt_sha256"],
                service_ratio=b["service_fps"]/a["service_fps"],encode_ratio=b["encode_fps"]/a["encode_fps"],
                steady_ratio=steady,loss_db=a["y_psnr"]-b["y_psnr"],bytes_ratio=b["payload_bytes"]/a["payload_bytes"],
                exact_output=exact,tail=tail,scope="matched post-run comparison",formal_authority=False)

def summarize(pairs,sources):
    need(1<=len(pairs)<=3,"bounded paired observations")
    need(all(p["source"] in sources for p in pairs),"unexpected tuning source")
    need(len({p["candidate_receipt"] for p in pairs})==len(pairs),"duplicate candidate receipt")
    ratios=[p["service_ratio"] for p in pairs]
    coverage=set(p["source"] for p in pairs)==set(sources)
    exact=all(p["exact_output"] for p in pairs)
    tail_complete=all(p["tail"] is not None for p in pairs)
    steady_complete=all(p["steady_ratio"] is not None for p in pairs)
    quality=all(p["loss_db"]<=0.5 and p["bytes_ratio"]<=1.05 and
                p["tail"] is not None and p["tail"]["pass_tail"] for p in pairs)
    reasons=[]
    if len(sources)<2 or not coverage:reasons.append("two distinct tuning sources required")
    if not tail_complete:reasons.append("aligned frame tail missing")
    if not steady_complete:reasons.append("steady-state timing missing")
    if not quality:reasons.append("quality/rate/tail limit not established")
    gain=median(ratios)
    if gain<1.10:
        reasons.append("median service gain below 10%; exact smaller-gain exception needs separate noise/cost evidence" if exact else "median service gain below 10%")
    return dict(status="HOLD" if reasons else "DIAGNOSTIC_FEASIBLE_METRICS_ONLY",reasons=reasons,
                median_service_ratio=gain,median_encode_ratio=median(p["encode_ratio"] for p in pairs),
                median_steady_ratio=median(p["steady_ratio"] for p in pairs) if steady_complete else None,
                max_loss_db=max(p["loss_db"] for p in pairs),max_bytes_ratio=max(p["bytes_ratio"] for p in pairs),
                exact_output=exact,source_count=len(set(p["source"] for p in pairs)),pairs=pairs,
                physical_qualification=False,formal_authority=False)

def choose(*,baseline,policies,sources,comparisons):
    need(type(policies) is tuple and 1<=len(policies)<=3 and policies[0]==baseline and len(set(policies))==len(policies),"predeclared finite policies")
    need(type(sources) is tuple and 1<=len(sources)<=3 and all(sha(x) for x in sources) and len(set(sources))==len(sources),"distinct tuning sources")
    need(set(comparisons)<=set(policies[1:]),"undeclared policy")
    # Conservative interpretation of frozen cap: at most three new paired
    # observations across all candidates, not per-source/cartesian expansion.
    need(sum(len(v) for v in comparisons.values())<=3,"total paired observation cap")
    reports={k:summarize(v,sources) for k,v in comparisons.items()}
    feasible=[k for k,r in reports.items() if r["status"]=="DIAGNOSTIC_FEASIBLE_METRICS_ONLY"]
    # Only metrics advisory: no independent/currentness/physical resource
    # gate or actual candidate selection is delegated to this helper.
    fastest=max(feasible,key=lambda k:(reports[k]["median_service_ratio"],-policies.index(k))) if feasible else None
    balanced=min(feasible,key=lambda k:(reports[k]["max_loss_db"],reports[k]["max_bytes_ratio"],-reports[k]["median_service_ratio"],policies.index(k))) if feasible else None
    return dict(status="METRICS_ADVISORY" if feasible else "HOLD",safe_no_change=baseline,fastest_measured=fastest,
                balanced_measured=balanced,reports=reports,missing_policies=[k for k in policies[1:] if k not in reports],
                integrated_qualification_required=True,formal_authority=False,default_promotion=False)
