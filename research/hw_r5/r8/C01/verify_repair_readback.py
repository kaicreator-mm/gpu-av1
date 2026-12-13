"""Read-only disposition of completed native CUDA work, not a new start.
Preserve the original failed supervisor and resource status verbatim.
"""
import argparse,json,sqlite3
from pathlib import Path
from schedule_portfolio import need
from stream_output import digest_file
from panel_host import stable_limits,load_witness,gpu_idle

def verify(root,baseline,witness):
    raw=root/"C"/"report.json";r=json.loads(raw.read_text());b=json.loads(baseline.read_text())
    q=r["context"];d=q["device"];w=d["score_scheduler"];bc=b["context"];bw=bc["device"]["score_scheduler"]
    l=q["r8_resident_lookahead"];dc=q["r8_dc_prepare"]
    res=json.loads((root/"C.resource.json").read_text())
    with sqlite3.connect((root/"attempts.sqlite").as_uri()+"?mode=ro",uri=True) as db:
        need(db.execute("select * from attempts").fetchall()==[("C","FAIL",None)],"immutable original disposition")
    need(res["status"]=="HOLD" and res["exit_code"]==1 and res["failure"]=="child failed" and not res["monitor_errors"],"original supervisor status")
    log=(root/"C.log").read_text()
    need("KeyError: 'groups'" in log and "base[\"groups\"]" in log,"actual post-encode schema error")
    stable_limits(res["before"],res["after"],cpus=(0,))
    window=load_witness(witness).verify_window(res["samples"],diagnostic_swapin=True)
    need(window==res["window"] and window["swap_out_pages"]==0,"raw host window")
    need(r["frames"]==b["frames"]==2 and r["dual_decoder_exact"] and b["dual_decoder_exact"],"actual dual decode")
    need(all(r[k]==b[k] for k in ("ivf_sha256","recon_sha256","ledger_sha256")),"exact historical output")
    need(digest_file(root/"C"/"selected.ivf")==r["ivf_sha256"],"selected IVF identity")
    need(d["context_destroyed"] and not d["cleanup_errors"] and q["ordered_io"]["context_destroyed"],"actual cleanup")
    need(d["frame_epoch"]["published"]==2 and d["frame_epoch"]["active"] is None and d["buffer_transaction"]["state"]=="retired","frame/transaction retirement")
    need(w["waves"]==w["enqueued"]==w["collected"]==d["frontier_batches"]==q["ordered_io"]["queued_downloads"] and w["state"]=="ready" and not w["outstanding"],"actual physical retirement")
    need(w["groups"]==bw["groups"]==10685 and w["candidates"]==bw["candidates"]==16285 and w["waves"]==2806 and bw["waves"]==3298,"same work")
    need(dc["variant"]=="avx2" and dc["pairs"]==l["lookahead"]["prepared"]==l["lookahead"]["prepared_consumed"]==21261 and l["avoided_submissions"]==bw["waves"]-w["waves"],"actual repaired preparation")
    need(q["native_cost"]["cost_calls"]==bc["native_cost"]["cost_calls"]==45862 and q["native_entropy"]["symbols"]==bc["native_entropy"]["symbols"]==33402,"original RD/entropy")
    need(d["device_plus_scratch"]==bc["device"]["device_plus_scratch"] and q["ordered_io"]["pinned_host_bytes"]==bc["ordered_io"]["pinned_host_bytes"],"same resource footprint")
    gpu_idle()
    return dict(status="ACTUAL_CODEC_AND_CUDA_EVIDENCE_VERIFIED_SUPERVISOR_FAIL_PRESERVED",
        original_attempt="FAIL",original_resource="HOLD",no_replay=True,formal_authority=False,
        actual_report_sha256=digest_file(raw),original_resource_sha256=digest_file(root/"C.resource.json"),
        original_ledger_sha256=digest_file(root/"attempts.sqlite"),historical_report_sha256=digest_file(baseline),
        baseline_wall_ns=bc["wall_ns"],candidate_wall_ns=q["wall_ns"],baseline_waves=bw["waves"],candidate_waves=w["waves"],
        prepare_ns=l["lookahead"]["prepare_ns"],dc=dc,window=window,selected_ivf=r["ivf_sha256"],
        device_plus_scratch=d["device_plus_scratch"],pinned=q["ordered_io"]["pinned_host_bytes"],
        scope="two real pictures, historical comparison not contemporaneous, no GPU utilization average retained")

if __name__=="__main__":
    ap=argparse.ArgumentParser()
    for k in ("root","baseline","witness","out"):ap.add_argument("--"+k,type=Path,required=True)
    a=ap.parse_args();r=verify(a.root,a.baseline,a.witness)
    with a.out.open("x") as f:json.dump(r,f,sort_keys=True)
    print(json.dumps(r,sort_keys=True))
