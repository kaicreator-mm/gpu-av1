"""Task-local historical comparison, not a new scheduler or physical admission.
Conservative policy: retain GPU resident baseline unless a measured matched
candidate clears a gain margin and provides positive overlap evidence.
"""
from capacity_choice import pinned
from schedule_portfolio import need

def compare_resident(baseline_path,baseline_sha,candidate_path,candidate_sha,*,baseline_report,candidate_report,same_source_pin,minimum_gain=0.05):
    need(type(same_source_pin) is str and len(same_source_pin)==64 and all(c in "0123456789abcdef" for c in same_source_pin),"source binding")
    need(type(minimum_gain) in (int,float) and 0<=minimum_gain<=0.5,"gain margin")
    a=pinned(baseline_path,baseline_sha);b=pinned(candidate_path,candidate_sha)
    for r,ref in ((a,baseline_report),(b,candidate_report)):
        report=pinned(*ref);c=report["context"]
        need(c["source_sha256"]==same_source_pin and c["qindex"]==208 and c["route"]=="wide-persistent-fixed-gop" and c["frames"]==2,"source/strategy binding")
        need(all(report[k]==r[k] for k in ("ivf_sha256","recon_sha256","ledger_sha256","frames","dual_decoder_exact")),"report/receipt binding")
        need(c["device"]["score_scheduler"]==r["wave"] if r is b else c["device"]["partition_motion_gpu"]==r["motion"],"actual provider binding")
        need(r["frames"]==2 and r["dual_decoder_exact"] is True and r["context_destroyed"] is True and r["formal_authority"] is False,"scoped receipt")
        need(type(r["wall_ns"]) is int and r["wall_ns"]>0,"wall timing")
    need(all(a[k]==b[k] for k in ("ivf_sha256","recon_sha256","ledger_sha256","frames")),"same selected output required")
    w=b["wave"];h=w["hybrid"];o=w["overlap_witness"]
    need(w["enqueued"]==w["collected"]==w["waves"] and not w["outstanding"] and not w["failed"] and w["state"]=="ready","wave retirement")
    need(h["cpu_groups"]+h["gpu_groups"]==w["groups"] and h["cpu_groups"]>0 and h["gpu_groups"]>0,"group coverage")
    need(o["sampled"]==o["retired"] and 0<=o["bracketed_cpu_waves"]<=o["sampled"],"marker accounting")
    ratio=a["wall_ns"]/b["wall_ns"]
    # The receipts were not a fresh randomized pair. Even a positive
    # historical ratio cannot establish a new route or authorize dispatch.
    reasons=[]
    if ratio<1+minimum_gain:reasons.append("observed_gain_below_margin")
    if not o["bracketed_cpu_waves"]:reasons.append("no_positive_conservative_bracket")
    reasons.append("historical_not_fresh_matched_pair")
    return dict(status="HISTORICAL_ADVISORY",selected="resident_gpu",candidate="fixed_cpu16_hybrid",
        reasons=reasons,source_pin=same_source_pin,baseline_receipt=baseline_sha,candidate_receipt=candidate_sha,
        baseline_report=baseline_report[1],candidate_report=candidate_report[1],
        observed_service_ratio=ratio,cpu_groups=h["cpu_groups"],gpu_groups=h["gpu_groups"],
        sampled=o["sampled"],positive_brackets=o["bracketed_cpu_waves"],minimum_gain=minimum_gain,
        fresh_pair_required=True,guard_recheck_required=True,formal_authority=False,default_promotion=False)
