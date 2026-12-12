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


def rank_resident_anchor(baseline_path,baseline_sha,hybrid_path,hybrid_sha,anchor_path,anchor_sha,*,baseline_report,hybrid_report,anchor_report,anchor_resource,same_source_pin,minimum_gain=0.05):
    """Consume actual C01 resident-only evidence; rank next diagnostic only.

    Keep long-session capacity measurements separate. These three receipts
    are not a fresh matched pair and cannot release C01 or authorize C02.
    """
    old=compare_resident(baseline_path,baseline_sha,hybrid_path,hybrid_sha,
        baseline_report=baseline_report,candidate_report=hybrid_report,
        same_source_pin=same_source_pin,minimum_gain=minimum_gain)
    a=pinned(baseline_path,baseline_sha);h=pinned(hybrid_path,hybrid_sha)
    b=pinned(anchor_path,anchor_sha);report=pinned(*anchor_report);c=report["context"]
    need(c["source_sha256"]==same_source_pin and c["qindex"]==208 and
         c["route"]=="wide-persistent-fixed-gop" and c["frames"]==2,"anchor source scope")
    need(all(report[k]==b[k] for k in ("ivf_sha256","recon_sha256","ledger_sha256","frames","dual_decoder_exact"))
         and all(a[k]==b[k] for k in ("ivf_sha256","recon_sha256","ledger_sha256","frames"))
         and b["dual_decoder_exact"] is True and b["context_destroyed"] is True
         and b["formal_authority"] is False and c["formal_authority"] is False
         and report["product_qualified"] is False,"anchor exact selected output")
    need(all(c.get(k) is True for k in ("r7_c01_resident_anchor","r7_anchor_correlation","r7_anchor_cost","r7_child_motion","r7_deferred","r7_prepared_launch","r7_queued_result"))
         and not c.get("r7_hybrid_small_cpu") and not c.get("r7_sampled_overlap"),"resident-only route")
    w=b["wave"];cost=b["cost"];d=c["device"];io=b["ordered_io"]
    need(d["score_scheduler"]==w and c["r7_anchor_cost_overlap"]==cost and
         c["ordered_io"]==io and d["partition_motion_gpu"]==b["motion"] and
         d["buffer_transaction"]==b["buffer_transaction"],"actual provider binding")
    need(w["enqueued"]==w["collected"]==w["waves"]==3298 and
         w["dispatches"]=={"cuda.sm70.resident_source":w["waves"]} and
         w["groups"]==10685 and w["candidates"]==16285 and
         "hybrid" not in w and not w["outstanding"] and not w["failed"] and
         w["state"]=="ready" and b["buffer_transaction"]["state"]=="retired" and
         b["buffer_transaction"]["completed"]==w["waves"] and
         io["queued_downloads"]==w["waves"],"resident-only retirement")
    need(cost["prepared"]==cost["reused"]>0 and cost["waves"]==w["waves"] and
         cost["samples"]>0 and 0<=cost["bracketed_first_costs"]<=cost["samples"] and
         cost["samples"]==sum(cost[k] for k in ("bracketed_first_costs","already_done","marker_not_ready","ambiguous")) and
         cost["bracketed_first_cost_ns"]>=0,"anchor correlation accounting")
    res=pinned(*anchor_resource);win=res["window"]
    need(res["status"]=="SCOPED_RESOURCE_PASS" and res["exit_code"]==0 and
         res["formal_authority"] is False and not res["monitor_errors"] and
         win["swap_in_pages"]==win["swap_out_pages"]==0 and res["after"]["swap_current"]==0,
         "scoped resource evidence")
    need(type(b["wall_ns"]) is int and b["wall_ns"]>0,"anchor wall timing")
    ratio=a["wall_ns"]/b["wall_ns"];overlap=cost["bracketed_first_costs"]>0 and cost["bracketed_first_cost_ns"]>0
    prefer=overlap and b["wall_ns"]<h["wall_ns"] and b["wall_ns"]<a["wall_ns"]
    return dict(status="HISTORICAL_ADVISORY",selected="resident_gpu",
        next_diagnostic="resident_anchor" if prefer else "resident_gpu",
        rejected_previous=old["candidate"],source_pin=same_source_pin,
        baseline_receipt=baseline_sha,hybrid_receipt=hybrid_sha,anchor_receipt=anchor_sha,
        anchor_report=anchor_report[1],anchor_resource=anchor_resource[1],
        observed_wall_throughput_ratio=ratio,observed_ratio_vs_hybrid=h["wall_ns"]/b["wall_ns"],
        clears_historical_margin=ratio>=1+minimum_gain,minimum_gain=minimum_gain,
        positive_brackets=cost["bracketed_first_costs"],sampled=cost["samples"],
        bracketed_cpu_ns=cost["bracketed_first_cost_ns"],prepared_reused=cost["reused"],
        scope="short historical same-output comparison, command brackets only, no sustained or multi-session throughput claim",
        fresh_pair_required=True,guard_recheck_required=True,c01_qualification_required=True,
        capacity_measurement_required=True,dispatch_authority=False,formal_authority=False,default_promotion=False)
