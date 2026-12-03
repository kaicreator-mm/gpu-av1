#!/usr/bin/env python3
"""Matched real codec comparison on the accepted F03 bounded service envelope."""
import argparse,hashlib,json,os,pathlib,signal,subprocess,sys,time
from smoke import rawframe,sha
import codec
from resident import ResidentInverse

HERE=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"f03"))
import run_session as guard

def decisions(l):
    return [[(p["plane"],p["nonzero"] if f["key"] else p["q"]) for b in f["blocks"] for p in b["planes"]] for f in l["frames"]]

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--work-dir",type=pathlib.Path,required=True)
    p.add_argument("--cuda-include")
    a=p.parse_args();scope=guard.require_memory_scope()
    d=a.work_dir.resolve()
    if d.exists():raise RuntimeError("fresh work directory required")
    d.mkdir(parents=True)
    guard.DEADLINE=time.monotonic()+115
    signal.signal(signal.SIGALRM,guard.alarm_expired)
    signal.setitimer(signal.ITIMER_REAL,115)
    b0=guard.gpu_snapshot()
    # Build is not charged to per-encode latency, but is inside the service deadline.
    start=time.monotonic()
    cuda=guard.find_cuda_include(a.cuda_include)
    cubin=guard.compile_kernel((guard.RESEARCH/"g06e"/"inverse.cu").read_bytes())
    c=d/"inverse.cubin";c.write_bytes(cubin)
    worker=d/"resident_worker"
    guard.run(["g++","-O3","-std=c++17","-Wall","-Wextra","-Werror","-I",str(cuda),
               str(HERE/"resident_worker.cpp"),"-Wl,-l:libcuda.so.1","-o",str(worker)],timeout=60)
    build_ms=(time.monotonic()-start)*1000
    # Equal warmed deterministic AC basis cache for both paths. No GPU warmup.
    t=time.monotonic()
    for n in (64,32):
        for pos in codec.ac.SCAN[1:]:codec.ac.inverse_basis(n,pos)
    basis_ms=(time.monotonic()-t)*1000
    rows=[]
    for name,n,keys,scene in [("motion3",3,(0,),False),("reset4",4,(0,2),True)]:
        raw=b"".join(rawframe(t,scene) for t in range(n))
        t=time.monotonic();v,y,l,phase=codec.encode(raw,keys)
        cpu_wall=(time.monotonic()-t)*1000
        before=guard.gpu_snapshot()
        t=time.monotonic();resident=ResidentInverse(worker,c,d/(name+".worker.log"))
        try:
            gv,gy,gl,gphase=codec.encode(raw,keys,backend=resident)
            device=resident.finish()
        except BaseException as primary:
            resident.abort(primary)
            raise
        gpu_wall=(time.monotonic()-t)*1000
        # No stream publication until successful close and exact CPU comparison.
        assert (gv,gy)==(v,y)
        assert decisions(l)==decisions(gl)
        assert [f["slots"] for f in l["frames"]]==[f["slots"] for f in gl["frames"]]
        assert [f["generation"] for f in l["frames"]]==[f["generation"] for f in gl["frames"]]
        assert device["records"][-1]["cleanup_errors"]==0 and not device["records"][-1]["quarantined"]
        after=guard.gpu_snapshot(require_idle=False)
        row=dict(case=name,input_sha256=sha(raw),ivf_sha256=sha(v),recon_sha256=sha(y),bytes=len(v),
                 frames=n,inter_batches=n-len(keys),selected_inverse_blocks=36*(n-len(keys)),exact=True,
                 cpu_wall_ms=cpu_wall,gpu_wall_ms=gpu_wall,cpu_phase=phase,gpu_phase=gphase,
                 cpu_inter_phases=[f["inverse_phase_ms"] for f in l["frames"] if not f["key"]],
                 gpu_inter_phases=[f["inverse_phase_ms"] for f in gl["frames"] if not f["key"]],
                 resident=device,gpu_before=before,gpu_after=after)
        rows.append(row);print(json.dumps(row),flush=True)
        # Wait for rolling utilization to settle, never stop unrelated work.
        time.sleep(2)
    report=dict(schema="gpu-av1-integrated-selected-inter-v1",rows=rows,initial_gpu=b0,
        resource_scope=scope,build_ms=build_ms,basis_warmup_ms=basis_ms,
        worker_sha256=sha(worker.read_bytes()),cubin_sha256=sha(c.read_bytes()),
        source_head=guard.run(["git","-C",str(guard.REPO),"rev-parse","HEAD"]).stdout.strip(),
        source_tree=guard.run(["git","-C",str(guard.REPO),"rev-parse","HEAD^{tree}"]).stdout.strip(),
        scope="CPU scalar reference vs selected inter GPU inverse; AC key and decisions stay CPU; one repeat per case; basis warmed equally; no production throughput claim")
    (d/"comparison.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    print(json.dumps(dict(report=str(d/"comparison.json"),sha256=sha((d/"comparison.json").read_bytes()))))
    signal.setitimer(signal.ITIMER_REAL,0)
if __name__=="__main__":main()
