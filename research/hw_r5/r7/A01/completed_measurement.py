"""Project completed short physical node receipts without touching the GPU.
Only report known counters; never infer sampled utilization or DMA overlap.
"""
import hashlib,json
from pathlib import Path
from measurement import nat,real

def pinned(path,sha):
    raw=Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=sha:raise ValueError("artifact pin")
    return json.loads(raw)

def project_completed(summary,summary_sha,report,report_sha,resource,resource_sha,*,source_sha):
    s=pinned(summary,summary_sha);r=pinned(report,report_sha);w=pinned(resource,resource_sha)
    c=r["context"];d=c["device"];o=s["ordered_io"]
    if not (s["dual_decoder_exact"] is True and r["dual_decoder_exact"] is True and r["product_qualified"] is False
            and s["context_destroyed"] is True and d["context_destroyed"] is True and o["context_destroyed"] is True
            and not d["cleanup_errors"] and s["formal_authority"] is False and c["formal_authority"] is False
            and w["status"]=="SCOPED_RESOURCE_PASS" and w["formal_authority"] is False and w["exit_code"]==0
            and not w["monitor_errors"] and w["window"]["status"]=="HOST_WINDOW_ONLY"
            and s["frames"]==r["frames"]==c["frames"] and c["source_sha256"]==source_sha
            and all(s[k]==r[k] for k in ("ivf_sha256","recon_sha256","ledger_sha256"))
            and o==c["ordered_io"] and s["device_bytes"]==d["device_plus_scratch"]):
        raise ValueError("completed evidence scope")
    n=nat(s["frames"],"frames",True);wall=nat(s["wall_ns"],"wall",True)
    samples=s["gpu_samples"]
    if not samples or any(nat(x["processes"],"processes")!=1 for x in samples):raise ValueError("GPU samples")
    unknown={k:dict(value=None,reason=why) for k,why in (
        ("encode_fps","wall includes external validation"),("sampled_gpu_active_percent","only process memory samples"),
        ("cpu_admitted_fraction","not collected"),("physical_dma_duration","API totals only"),
        ("sm_occupancy","not collected"),("quality","no PSNR measurement"),("payload_bytes","not recorded in summary"))}
    return dict(schema="r7.measurement.v1",source_receipt_sha256=summary_sha,report_sha256=report_sha,resource_sha256=resource_sha,
                source_sha256=source_sha,frames=n,service_fps=n*1e9/wall,encode_fps=None,
                sampled_gpu_active_percent=None,cpu_admitted_fraction=None,gpu_peak_bytes=max(nat(x["bytes"],"GPU bytes") for x in samples),
                score_waves=nat(d["frontier_batches"],"waves"),device_launches=nat(d["launches"],"launches"),
                device_upload_bytes=nat(d["upload_bytes"],"upload"),device_download_bytes=nat(d["download_bytes"],"download"),
                done_waits=nat(o["done_waits"],"done"),staging_waits=nat(o["staging_waits"],"staging"),
                queued_downloads=nat(o.get("queued_downloads",0),"queued"),
                host_swap_in_pages=nat(w["window"]["swap_in_pages"],"swap-in"),host_swap_out_pages=nat(w["window"]["swap_out_pages"],"swap-out"),
                ivf_sha256=s["ivf_sha256"],recon_sha256=s["recon_sha256"],ledger_sha256=s["ledger_sha256"],
                unknown=unknown,scope="child wall incl validation; device counters not physical time; sampled process peak not full VRAM peak",
                formal_authority=False,physical_qualification=False)
