"""One physical A/B arm; run in each exact source tree with shared artifacts."""
import argparse,cProfile,pstats,json,signal,time,os
from pathlib import Path
from encode_cli import NativeCPU,execute,build,sha,need,guard,bounded_gpu
from test_cdef import fixture,G,PARAMS
def idle():
    for attempt in range(6):
        try:return guard.gpu_snapshot()
        except RuntimeError as e:
            if "compute_apps=[]" not in str(e) or "memory=3MiB" not in str(e) or attempt==5:raise
            time.sleep(1)
p=argparse.ArgumentParser();p.add_argument("root",type=Path);p.add_argument("label");p.add_argument("--build",action="store_true");p.add_argument("--cpu",action="store_true");p.add_argument("--profile",action="store_true");a=p.parse_args()
scope=bounded_gpu();initial=idle()
root=a.root;root.mkdir(exist_ok=True);out=root/a.label;out.mkdir()
if a.build:build(root/"build",True,True)
lib=root/"build/native.so";motion=root/"build/motion.so";cubin=(root/"build/search.cubin").read_bytes()
raw=fixture(G)*2
opts=dict(adaptive=True,adaptive_inter=True,intra_tx=True,tx_select=2,rd_zero=True,deblock_level=32,deblock_chroma=24,deblock_sharpness=2,cdef_params=PARAMS)
prior=json.loads(Path("results/adaptive-fused-v100-smoke/report.json").read_text()) if Path("results/adaptive-fused-v100-smoke/report.json").exists() else json.loads(Path("results/adaptive-hotpath-v100-smoke/report.json").read_text())
need(sha(raw)==prior["input_sha256"],"fixture identity")
if a.label.startswith("new"):os.environ["GPU_AV1_EXPERIMENTAL_SERIAL"]="1"
n=NativeCPU(lib,G,max_frames=8,qindex=160)
prof=cProfile.Profile()
if a.profile:prof.enable()
v,y,l,m=execute(raw,(0,),n,motion,None if a.cpu else cubin,gpu_adaptive=not a.cpu,**opts)
if a.profile:prof.disable()
need((sha(v),sha(y))==(prior["ivf_sha256"],prior["recon_sha256"]),"archived exact")
if not a.cpu:
    d=m["device"]
    need(n.calls["native_ac"]==0 and d["compact_ac"]==d["ac"]==9799 and d["launches"]==5583 and d["context_destroyed"],"dispatch exact")
    if a.label.startswith("new"):need(d["serial_batches"]==5583,"all compact use prepared transaction")
r=dict(label=a.label,geometry=G,frames=2,qindex=160,input_sha256=sha(raw),ivf_sha256=sha(v),recon_sha256=sha(y),ledger_sha256=sha(json.dumps(l,sort_keys=True,separators=(",",":")).encode()),metrics=m,initial=initial,after=guard.gpu_snapshot(require_idle=False),scope=scope,cubin_sha256=sha(cubin),native_sha256=sha(lib.read_bytes()))
if a.profile:
    stats=pstats.Stats(prof).strip_dirs()
    rows=[dict(file=k[0],line=k[1],function=k[2],calls=x[1],self_seconds=x[2],cumulative_seconds=x[3]) for k,x in stats.stats.items()]
    r["profile"]=dict(total_seconds=stats.total_tt,hotspots=sorted(rows,key=lambda r:-r["self_seconds"])[:50])
    stats.sort_stats("tottime").print_stats(20)
(out/"report.json").write_text(json.dumps(r,indent=2,sort_keys=True)+"\n")
(out/"adaptive.ivf").write_bytes(v);(out/"recon.yuv").write_bytes(y)
print("RUN",a.label,json.dumps({k:v for k,v in r.items() if k!="profile"}),flush=True)
signal.setitimer(signal.ITIMER_REAL,0)
