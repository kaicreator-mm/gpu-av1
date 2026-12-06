"""Same-host interleaved A/B with identical native library and CUDA cubin."""
import cProfile,pstats,json,signal,sys,time
from pathlib import Path
from unittest.mock import patch
from encode_cli import NativeCPU,execute,build,sha,need,guard,bounded_gpu
from adaptive_gpu import AdaptiveGPU
from test_cdef import fixture,G,PARAMS
def idle():
    for attempt in range(6):
        try:return guard.gpu_snapshot()
        except RuntimeError as e:
            if "compute_apps=[]" not in str(e) or "memory=3MiB" not in str(e) or attempt==5:raise
            time.sleep(1)
scope=bounded_gpu();initial=idle()
out=Path(sys.argv[1]);out.mkdir()
lib,motion,cubin=build(out/"build",True,True)
raw=fixture(G)*2
opts=dict(adaptive=True,adaptive_inter=True,intra_tx=True,tx_select=2,rd_zero=True,deblock_level=32,deblock_chroma=24,deblock_sharpness=2,cdef_params=PARAMS)
prior=json.loads(Path("results/adaptive-hotpath-v100-smoke/report.json").read_text())
need(sha(raw)==prior["input_sha256"],"fixture identity")
runs=[]
expected=None
for mode in ("cpu-old","cpu-fused","gpu-old","gpu-fused","gpu-fused","gpu-old"):
    gpu=mode.startswith("gpu");fused=mode.endswith("fused")
    if gpu:idle()
    n=NativeCPU(lib,G,max_frames=8,qindex=160)
    # Disable only fused dispatch to reproduce previous scheduler path.
    from contextlib import ExitStack
    with ExitStack() as stack:
        if not fused:
            stack.enter_context(patch.object(NativeCPU,"adaptive_anchor",None))
            stack.enter_context(patch.object(AdaptiveGPU,"adaptive_anchor",None))
        v,y,l,m=execute(raw,(0,),n,motion,cubin if gpu else None,gpu_adaptive=gpu,**opts)
    need((sha(v),sha(y))==(prior["ivf_sha256"],prior["recon_sha256"]),"archived exact")
    if expected is None:expected=(v,y,l)
    need((v,y,l)==expected,"decision exact")
    if gpu:
        d=m["device"]
        need(n.calls["native_ac"]==0 and d["compact_ac"]==d["ac"]==9799 and d["launches"]==5583 and d["context_destroyed"],"GPU dispatch exact")
        need(d["dc"]==5880,"DC count")
    need(n.calls["dc"]==n.calls["projections"]==5880,"anchor counters")
    runs.append(dict(mode=mode,metrics=m,calls=n.calls.copy()))
    print("RUN",mode,json.dumps(m),flush=True)
idle()
n=NativeCPU(lib,G,max_frames=8,qindex=160);prof=cProfile.Profile();prof.enable()
v,y,l,m=execute(raw,(0,),n,motion,cubin,gpu_adaptive=True,**opts)
prof.disable();need((v,y,l)==expected,"profile parity")
stats=pstats.Stats(prof).strip_dirs()
rows=[dict(file=k[0],line=k[1],function=k[2],calls=x[1],self_seconds=x[2],cumulative_seconds=x[3]) for k,x in stats.stats.items()]
stats.sort_stats("tottime").print_stats(25)
after=guard.gpu_snapshot(require_idle=False)
r=dict(base="b43f67ab95c0d01fae14aa2a4345a22432770430",geometry=G,frames=2,qindex=160,input_sha256=sha(raw),ivf_sha256=sha(v),recon_sha256=sha(y),cpu_gpu_ledger_exact=True,physical_cuda=True,runs=runs,profile=dict(total_seconds=stats.total_tt,metrics=m,hotspots=sorted(rows,key=lambda r:-r["self_seconds"])[:50]),scope=scope,initial=initial,after=after)
(out/"adaptive.ivf").write_bytes(v);(out/"recon.yuv").write_bytes(y)
(out/"report.json").write_text(json.dumps(r,indent=2,sort_keys=True)+"\n")
print("REPORT",json.dumps({k:v for k,v in r.items() if k!="profile"}),flush=True)
signal.setitimer(signal.ITIMER_REAL,0)
