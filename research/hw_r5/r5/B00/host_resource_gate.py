"""Linux host resource witness for B00; no GPU or lease authority.
Formal measurements must additionally bind actual workload/cgroup and both leases.
"""
import json
import os
from pathlib import Path
import time

GIB = 1 << 30
HOST_MAX = 48 * GIB
RESERVE = 8 * GIB
PINNED_MAX = GIB

def need(ok, msg):
    if not ok:
        raise ValueError(msg)

def fields(text, keys, *, kib=False):
    found = {}
    for line in text.splitlines():
        parts = line.replace(":", " ", 1).split()
        if parts and parts[0] in keys:
            need(parts[0] not in found and len(parts) >= 2, "duplicate/missing field value")
            if kib:
                need(len(parts)==3 and parts[2]=="kB", "unexpected memory unit")
            val = int(parts[1])
            need(val >= 0, "negative counter")
            found[parts[0]] = val * (1024 if kib else 1)
    need(found.keys() == set(keys), "missing resource counter")
    return found

def snapshot(proc=Path("/proc")):
    proc = Path(proc)
    m = fields((proc/"meminfo").read_text(), {"MemAvailable","MemTotal","SwapFree","SwapTotal"},kib=True)
    v = fields((proc/"vmstat").read_text(), {"pswpin","pswpout"})
    need(m["MemAvailable"] <= m["MemTotal"] and m["SwapFree"] <= m["SwapTotal"], "inconsistent memory")
    return dict(available_bytes=m["MemAvailable"], total_bytes=m["MemTotal"],
                swap_used_bytes=m["SwapTotal"]-m["SwapFree"], swap_in_pages=v["pswpin"],
                swap_out_pages=v["pswpout"], timestamp_ns=time.monotonic_ns(),
                boot_id=(proc/"sys/kernel/random/boot_id").read_text().strip(),
                affinity=sorted(os.sched_getaffinity(0)))

def admit_host(sample, *, host_bytes, pinned_bytes, threads):
    for value in (host_bytes,pinned_bytes,threads):
        need(type(value) is int and value >= 0,"invalid resource request")
    need(1 <= threads <= 16 and threads <= len(sample["affinity"]), "CPU affinity capacity")
    need(pinned_bytes <= min(PINNED_MAX,host_bytes), "pinned budget")
    limit = min(HOST_MAX, sample["available_bytes"]-RESERVE)
    need(limit >= 0 and host_bytes <= limit, "host budget/reserve")
    return dict(status="HOST_PREFLIGHT_ONLY", host_limit_bytes=limit,
                requested_host_bytes=host_bytes, requested_pinned_bytes=pinned_bytes,
                threads=threads, formal_authority=False)

def verify_window(samples, *, diagnostic_swapin=False):
    """Strict formal default. Existing allocated swap is not active paging.
    Samples are system-wide; no attribution to a particular process is claimed.
    """
    need(len(samples) >= 2, "at least two samples")
    first = samples[0]
    need(bool(first["boot_id"]), "missing boot identity")
    for a,b in zip(samples,samples[1:]):
        need(b["boot_id"] == first["boot_id"] and b["timestamp_ns"]>a["timestamp_ns"],
             "clock/boot drift")
        need(b["swap_in_pages"] >= a["swap_in_pages"] and
             b["swap_out_pages"] >= a["swap_out_pages"], "counter regression")
        need(b["affinity"] == first["affinity"], "affinity drift")
    need(min(s["available_bytes"] for s in samples) >= RESERVE, "host pressure")
    ins = samples[-1]["swap_in_pages"]-first["swap_in_pages"]
    outs = samples[-1]["swap_out_pages"]-first["swap_out_pages"]
    need(outs == 0, "active swap-out")
    need(ins == 0 or diagnostic_swapin is True, "active swap-in")
    return dict(status="HOST_WINDOW_ONLY", swap_in_pages=ins,swap_out_pages=outs,
                min_available_bytes=min(s["available_bytes"] for s in samples),
                sample_count=len(samples),diagnostic_swapin_exception=diagnostic_swapin,
                formal_authority=False)

if __name__=="__main__":
    # Read-only witness, not formal benchmarking or GPU admission.
    a=snapshot()
    result=admit_host(a,host_bytes=2*GIB,pinned_bytes=0,threads=2)
    time.sleep(.2)
    b=snapshot()
    print(json.dumps(dict(preflight=result,window=verify_window([a,b]),
                          affinity_count=len(a["affinity"])),sort_keys=True))
