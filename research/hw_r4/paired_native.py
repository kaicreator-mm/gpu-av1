"""B01 host diagnostic: pinned exact native serial/continuous ABBA, not Q01.
Uses real codec outputs; physical CUDA and correlated activity remain separate."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import resource
import statistics
import subprocess
import time

ORDER = ("serial", "continuous", "continuous", "serial")
ARTIFACTS = ("ivf", "yuv", "tile", "ledger", "proposals")
REPORT_KEYS = dict(ivf="ivf_sha256", yuv="recon_sha256", tile="tile_sha256",
                   ledger="canonical_sha256", proposals="proposal_sha256")
NUMERIC = ("sb", "candidates", "ac", "prepared", "conditional", "reused")
def need(ok, why):
    if not ok:
        raise RuntimeError(why)
def sha(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()
def summarize(runs):
    need(len(runs) >= 4 and len(runs) % 4 == 0, "incomplete ABBA")
    need(tuple(r["mode"] for r in runs) == ORDER * (len(runs)//4), "ABBA order")
    first = runs[0]
    for r in runs:
        need(r["artifacts"] == first["artifacts"], "output mismatch")
        need(all(r["stats"][k] == first["stats"][k] for k in NUMERIC),
             "numeric workload mismatch")
        need(r["wall_ns"] > 0 and r["stats"]["wall_ns"] > 0, "invalid timing")
    result = {}
    for mode in ("serial", "continuous"):
        times = [r["wall_ns"]/1e9 for r in runs if r["mode"] == mode]
        median = statistics.median(times)
        result[mode] = dict(seconds=times, median_seconds=median,
                            range_over_median=(max(times)-min(times))/median,
                            fps=2/median)
    # Adjacent paired comparisons in both temporal directions.
    pairs = [runs[i+j:i+j+2] for i in range(0,len(runs),4) for j in (0,2)]
    result["paired_serial_over_continuous"] = [
        next(r["wall_ns"] for r in p if r["mode"]=="serial") /
        next(r["wall_ns"] for r in p if r["mode"]=="continuous") for p in pairs]
    return result

def run(a):
    expected=json.loads(a.reference.read_text())
    need(expected["exact"] and expected["dual_decoder_exact"], "unqualified reference")
    w,h=expected["geometry"]
    need(expected["frames"]==2, "two-frame scope")
    need(a.cpu in os.sched_getaffinity(0), "CPU outside current affinity")
    need(a.rounds in (1,2,3), "bounded rounds")
    need(sha(a.exe)==a.exe_sha256, "executable pin")
    need(sha(a.native)==expected["algorithm_sha256"], "algorithm pin")
    need(sha(a.input)==a.input_sha256, "input pin")
    with a.input.open("rb") as f:
        consumed=hashlib.sha256(f.read(w*h*3)).hexdigest()
    need(consumed==expected["source_sha256"], "consumed source mismatch")
    a.out.mkdir(parents=True,exist_ok=False)
    inputs={k:sha(getattr(a,k)) for k in ("exe","native","input","reference")}
    runs=[]
    for i,mode in enumerate(ORDER*a.rounds):
        prefix=a.out/f"{i:02d}-{mode}"
        cmd=["taskset","-c",str(a.cpu),str(a.exe),str(a.native),str(a.input),
             str(w),str(h),str(prefix)]+(["serial"] if mode=="serial" else [])
        before=resource.getrusage(resource.RUSAGE_CHILDREN)
        load_before=os.getloadavg()
        start=time.monotonic_ns()
        child=subprocess.run(cmd,check=True,capture_output=True,text=True,timeout=90,
                             env={**os.environ,"OMP_NUM_THREADS":"1"})
        elapsed=time.monotonic_ns()-start
        after=resource.getrusage(resource.RUSAGE_CHILDREN)
        stats=json.loads(child.stdout)
        artifacts={k:sha(str(prefix)+"."+k) for k in ARTIFACTS}
        need(all(artifacts[k]==expected[v] for k,v in REPORT_KEYS.items()),
             f"reference mismatch: {i} {mode}")
        need(all(stats[k]==expected["native"][k] for k in NUMERIC), "workload mismatch")
        if mode=="continuous":
            need(stats["runtime_jobs"]==stats["sb"] and 0<stats["runtime_peak"]<=4
                 and stats["runtime_bytes"]<=2*1024*1024, "runtime accounting")
        else:
            need(stats["runtime_jobs"]==stats["runtime_peak"]==0, "serial path mismatch")
        runs.append(dict(mode=mode,wall_ns=elapsed,stats=stats,artifacts=artifacts,
                         user_seconds=after.ru_utime-before.ru_utime,
                         system_seconds=after.ru_stime-before.ru_stime,
                         load_before=load_before,load_after=os.getloadavg()))
    need(inputs=={k:sha(getattr(a,k)) for k in inputs}, "input changed during run")
    result=dict(schema="hw-r4.b01.paired-native-host.v1",scope="two-frame fixed GLOBALMV diagnostic, single logical CPU, not Q01 or physical GPU acceptance",
                geometry=[w,h],cpu=a.cpu,affinity=sorted(os.sched_getaffinity(0)),
                source_sha256=consumed,inputs=inputs,order=list(ORDER)*a.rounds,
                runs=runs,summary=summarize(runs),exact_reference=True,
                thresholds_frozen=False,physical_gpu=False,dual_decoder_reused=True,
                correlated_activity=None,physical_transfer_bytes=None)
    (a.out/"report.json").write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
    print(json.dumps(result["summary"],sort_keys=True))

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("exe","native","input","reference","out"):
        p.add_argument("--"+name,type=Path,required=True)
    for name in ("exe-sha256","input-sha256"):
        p.add_argument("--"+name,required=True)
    p.add_argument("--cpu",type=int,required=True)
    p.add_argument("--rounds",type=int,default=1)
    run(p.parse_args())
