"""R7 lightweight receipt projection. CPU-only, no encoder or GPU ownership."""
import hashlib
import json
import math

def digest(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()

def nat(v, name, positive=False):
    if type(v) is not int or v < int(positive):
        raise ValueError(name)
    return v

def real(v, name, lo=0, hi=float("inf")):
    if type(v) not in (int,float) or not math.isfinite(v) or not lo<=v<=hi:
        raise ValueError(name)
    return v

def project(receipt, expected_digest):
    if digest(receipt)!=expected_digest:
        raise ValueError("receipt identity")
    if receipt.get("status")!="SCOPED_A01_INVOCATION_RECEIPT" or not all(receipt.get(k) is True for k in ("dual_decode_exact","resource_pass","released")):
        raise ValueError("receipt not successful")
    n=nat(receipt["frames"],"frames",True)
    e=nat(receipt["encode_merge_ns"],"encode",True)
    s=nat(receipt["service_ns"],"service",True)
    if s<e:raise ValueError("service duration")
    t=receipt["telemetry"];w=receipt["workers"];score=receipt["score_timing"]
    if not w or t.get("sampled_not_sm_occupancy") is not True:raise ValueError("telemetry scope")
    waves=nat(score["waves"],"waves")
    if waves!=sum(nat(x["score_event_timing"]["count"],"worker waves") for x in w):raise ValueError("wave accounting")
    def total(group,key):
        return sum(nat(x[group][key],key) for x in w)
    return {"schema":"r7.measurement.v1","source_receipt_sha256":expected_digest,
        "source_sha256":receipt["source_sha256"],"manifest_sha256":receipt["manifest"],
        "frames":n,"encode_fps":n*1e9/e,"service_fps":n*1e9/s,
        "sampled_gpu_active_percent":real(t["mean_active_gpu_percent"],"gpu",0,100),
        "cpu_admitted_fraction":real(t["cpu_admitted_capacity_fraction"],"cpu",0,1),
        "gpu_peak_bytes":nat(receipt["gpu_peak_bytes"],"peak"),
        "score_waves":waves,"score_launches":total("score_provider","launches"),
        "score_upload_bytes":total("score_provider","upload_bytes"),
        "score_download_bytes":total("score_provider","download_bytes"),
        "motion_upload_bytes":total("motion","motion_upload_bytes"),
        "motion_download_bytes":total("motion","motion_download_bytes"),
        "score_wait_host_api_sum_ns":nat(score["wait_host_api_sum_ns"],"wait"),
        "score_device_event_sum_ns":nat(score["score_device_event_sum_ns"],"event"),
        "payload_bytes":nat(receipt["payload_bytes"],"payload",True),
        "y_psnr":real(receipt["y_psnr"],"psnr"),
        "ivf_sha256":receipt["ivf_sha256"],"recon_sha256":receipt["recon_sha256"],
        "host_swap_in_pages":nat(receipt["host_swap_in_pages"],"swap-in"),
        "host_swap_out_pages":nat(receipt["host_swap_out_pages"],"swap-out"),
        "unknown":dict(receipt["unknown"],physical_dma_duration={"value":None,"reason":"API sums are not physical DMA time"},sm_occupancy={"value":None,"reason":"sampled activity is not occupancy"}),
        "scope":"recorded worker/provider counters; overlapping timing sums are not wall time",
        "formal_authority":False,"physical_qualification":False}

def paired(a,b):
    if a["source_sha256"]!=b["source_sha256"] or a["frames"]!=b["frames"]:
        raise ValueError("unmatched source extent")
    return {"encode_ratio":b["encode_fps"]/a["encode_fps"],"service_ratio":b["service_fps"]/a["service_fps"],
            "same_output":all(a[k]==b[k] for k in ("ivf_sha256","recon_sha256","payload_bytes","y_psnr")),
            "formal_authority":False}

if __name__=="__main__":
    import argparse
    from pathlib import Path
    p=argparse.ArgumentParser()
    p.add_argument("receipt",type=Path);p.add_argument("digest")
    args=p.parse_args()
    print(json.dumps(project(json.loads(args.receipt.read_text()),args.digest),sort_keys=True,allow_nan=False))
