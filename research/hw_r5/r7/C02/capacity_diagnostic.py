"""Read-only diagnostic of a completed encode refused by stricter outer gate.
Never alters original attempts, generates a qualification receipt or admits work.
"""
import json,sqlite3
from pathlib import Path
from schedule_portfolio import need
from stream_output import digest_file

def diagnose(root,manifest,manifest_sha,*,report_sha,resource_sha,ledger_sha,composition_sha):
    from collect import collect
    from runner import summarize
    root=Path(root).resolve();manifest=Path(manifest).resolve()
    p=root/"A";enc=p/"encode";zpath=p/"encode.resource.json";rpath=enc/"report.json"
    ledger=root/"attempts.sqlite"
    need(all(digest_file(f)==h for f,h in ((ledger,ledger_sha),(zpath,resource_sha),(rpath,report_sha),(manifest,manifest_sha))),"diagnostic evidence pin")
    with sqlite3.connect(ledger.as_uri()+"?mode=ro",uri=True) as db:
        need(db.execute("SELECT arm,status,receipt FROM attempts ORDER BY arm").fetchall()==[("A","FAIL",None)],"preserve failed outer attempt")
    r=collect(p,manifest,"BBB360","A",manifest_sha)
    z=json.loads(zpath.read_text());c=json.loads(rpath.read_text())["context"]
    need(c["r7_capacity_policy"]["id"]==composition_sha and r["strict_no_active_swap"] is False and
         r["diagnostic_swapin_exception"] is True and r["host_swap_in_pages"]==1 and r["host_swap_out_pages"]==0 and
         z["before"]["swap_current"]==z["after"]["swap_current"]==z["after"]["swap_max"]==0 and
         z["status"]=="SCOPED_RESOURCE_PASS" and not z["monitor_errors"],"scoped incidental swap-in only")
    t=summarize(z["gpu_window"]["samples"],2)
    phases=[];counts=dict(waves=0,groups=0,candidates=0,plan_ns=0,enqueue_ns=0,collect_ns=0,cost_cpu_ns=0,prepared_costs=0,brackets=0,samples=0)
    for i in range(3):
        g=json.loads((enc/f"gop-{i:05d}.json").read_text());x=g["report"]["context"];d=x["device"];w=d["score_scheduler"];a=x["r7_anchor_cost_overlap"]
        need(x["r7_capacity_policy"]["id"]==composition_sha and d["context_destroyed"] is True and not d["cleanup_errors"] and
             w["waves"]==w["enqueued"]==w["collected"]==d["buffer_transaction"]["completed"] and
             d["buffer_transaction"]["state"]=="retired" and not w["outstanding"] and not w["failed"] and
             w["dispatches"]=={"cuda.sm70.resident_source":w["waves"]} and a["prepared"]==a["reused"] and
             0<=a["bracketed_first_costs"]<=a["samples"],"actual worker evidence")
        for k in ("waves","groups","candidates","plan_ns","enqueue_ns","collect_ns"):
            need(type(w[k]) is int and w[k]>=0,"counter domain");counts[k]+=w[k]
        for k,v in (("cost_cpu_ns",a["cpu_ns"]),("prepared_costs",a["prepared"]),("brackets",a["bracketed_first_costs"]),("samples",a["samples"])):
            need(type(v) is int and v>=0,"cost counter domain");counts[k]+=v
        phases.append(dict(gop=i,lane=c["execution"][i]["lane"],duration_ns=r["workers"][i]["duration_ns"],waves=w["waves"],groups=w["groups"],candidates=w["candidates"]))
    need(counts["waves"]>0 and counts["samples"]>0,"observed work")
    w=counts["waves"];duration=r["worker_interval_sum_ns"]
    return dict(status="DIAGNOSTIC_ONLY_OUTER_FAIL_RETAINED",reason="one global incidental swap-in; strict prospective pair gate refused",
        original_attempt="FAIL",remaining_original_pair_dispatch=False,formal_authority=False,default_promotion=False,dispatch_authority=False,
        composition_sha256=composition_sha,source_sha256=r["source_sha256"],frames=r["frames"],encode_merge_ns=r["encode_merge_ns"],
        encode_merge_fps=r["encode_merge_fps"],ivf_sha256=r["ivf_sha256"],recon_sha256=r["recon_sha256"],semantic_ledger_sha256=r["semantic_ledger_sha256"],
        manifest_sha256=manifest_sha,report_sha256=report_sha,resource_sha256=resource_sha,ledger_sha256=ledger_sha,
        gpu_peak_bytes=r["gpu_peak_bytes"],telemetry=t,counts=counts,
        mean_groups_per_wave=counts["groups"]/w,mean_candidates_per_wave=counts["candidates"]/w,
        mean_plan_us=counts["plan_ns"]/w/1000,mean_enqueue_us=counts["enqueue_ns"]/w/1000,
        mean_collect_us=counts["collect_ns"]/w/1000,observed_worker_interval_sum_ns=duration,
        worker_phases=phases,scope="host-side counters across overlapping workers, not additive critical path or SM occupancy",
        next_hypothesis="reduce causal score-wave host overhead, then test three sessions; retain same-output and live resource limits")
