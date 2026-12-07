"""Ingest R02 physical calibration; never infer mixed useful throughput.
Retain actual counters, resource observations, and explicit unknowns."""
import argparse
import hashlib
import json
import pathlib
import re

def require(ok, why):
    if not ok:
        raise ValueError(why)

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def usage(path):
    text=path.read_text()
    def number(field):
        m=re.search(r"^\s*"+re.escape(field)+r":\s*(\d+)\s*$",text,re.M)
        require(m is not None,field)
        return int(m.group(1))
    require(number("Exit status")==0,"process failure")
    return {"peak_rss_bytes":number("Maximum resident set size (kbytes)")*1024,
            "process_swaps":number("Swaps")}

def ingest(d):
    d=pathlib.Path(d)
    dma=json.loads((d/"dma.jsonl").read_text())
    neutral=json.loads((d/"neutral.jsonl").read_text())
    legacy=[json.loads(s) for s in (d/"legacy.jsonl").read_text().splitlines()]
    require(dma["exact"] is True and dma["context_destroyed"] is True and
            dma["actual_cross_stream_wait"] is True and dma["terminal_credits_zero"] is True,
            "DMA completion")
    require(neutral["exact"] is True and neutral["terminal_credits_zero"] is True and
            neutral["cancel_quiesced"] is True and neutral["cancel_proof_denied"] is True,
            "provider completion")
    require(dma["h2d_bytes"]==dma["d2d_bytes"]==dma["d2h_bytes"] and
            0<=dma["h2d_event_ms"]<=dma["chain_event_ms"],"DMA counters")
    require((d/"before-swap.txt").read_bytes()==(d/"after-swap.txt").read_bytes(),"swap activity")
    idle=(d/"idle.log").read_text().splitlines()
    require(len(idle)>=2 and all(x.endswith("memory_used_util=0,0 compute_apps=") for x in idle[-2:]),"idle proof")
    require(sha(d/"selected.bin")==sha(d/"legacy-selected.bin"),"numeric mismatch")
    modes={x["mode"]:x for x in legacy if "mode" in x}
    require(modes["baseline"]["candidates"]==modes["resident"]["candidates"] and
            modes["baseline"]["context_destroyed"] and modes["resident"]["context_destroyed"],"legacy work")
    result={"scope":"physical calibration, not S06/Q01 evaluation",
      "dma":{"actual_bytes":{"h2d":dma["h2d_bytes"],"d2d":dma["d2d_bytes"],"d2h":dma["d2h_bytes"]},
             "driver_event_ms":{"upload":dma["h2d_event_ms"],"dependent_chain":dma["chain_event_ms"]},
             "device_bytes":dma["device_bytes"],"pinned_bytes":dma["pinned_bytes"],"proofs":dma["proofs"],
             **usage(d/"dma-resource.log")},
      "neutral_retained":{"candidates":neutral["candidates"],"selected":neutral["selected"],
             "proofs":neutral["proofs"],"retired_versions":neutral["retired_versions"],
             "actual_bytes":{"h2d":neutral["h2d"],"d2h":neutral["d2h"]},
             "device_plus_scratch_bytes":neutral["device_bytes"]+neutral["scratch_bound"],
             "pinned_bytes":neutral["pinned_bytes"],"terminal_credits_zero":True,
             **usage(d/"neutral-resource.log")},
      "legacy_same_numeric":{"baseline_bytes":modes["baseline"]["h2d"]+modes["baseline"]["d2h"],
             "resident_bytes":modes["resident"]["h2d"]+modes["resident"]["d2h"],
             "candidates_per_mode":modes["resident"]["candidates"],**usage(d/"legacy-resource.log")},
      "idle_verified":True,"swap_counters_unchanged":True,"exact_output_sha256":sha(d/"selected.bin"),
      "unknown":{k:{"value":None,"reason":v} for k,v in {
        "correlated_cpu_gpu_dma_overlap":"separate DMA chain event durations are not correlated mixed execution intervals",
        "useful_mixed_throughput":"no S05/S06 actual mixed run or prospective paired evaluation",
        "queue_wait_distribution":"provider witness does not trace every queue timestamp",
        "planning_dispatch_overhead":"no S04/S05 coordinator in this witness",
        "per_work_latency_distribution":"not collected by R02 fixture",
        "full_codec_comparator":"C01 suspended; Q01 pin after C01/X01",
        "device_driver_context_overhead":"explicit allocation plus scratch accounted; driver-private overhead not separately measured"
      }.items()},
      "physical_qualification":False,
      "artifacts":{p.name:sha(p) for p in sorted(d.iterdir()) if p.is_file()}}
    return result

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("physical_dir")
    p.add_argument("output",type=pathlib.Path)
    a=p.parse_args()
    a.output.write_text(json.dumps(ingest(a.physical_dir),indent=2)+"\n")
