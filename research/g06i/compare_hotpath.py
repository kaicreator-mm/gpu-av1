import cProfile,pstats,json,signal,sys,time
from pathlib import Path
from encode_cli import NativeCPU,execute,sha,need,guard,bounded_gpu
from test_cdef import fixture,G,PARAMS
def idle():
    # Keep the idle admission check; allow recent utilization sampling
    # to settle after this process has destroyed its own CUDA context.
    for attempt in range(6):
        try:return guard.gpu_snapshot()
        except RuntimeError as e:
            if 'compute_apps=[]' not in str(e) or 'memory=3MiB' not in str(e):raise
            if attempt==5:raise
            time.sleep(1)
scope=bounded_gpu();initial=idle()
root=Path(sys.argv[1]);out=root/"optimized-confirm";out.mkdir()
lib=root/"profile/build/native.so";motion=root/"profile/build/motion.so";cubin=(root/"profile/build/search.cubin").read_bytes()
raw=fixture(G)*2
opts=dict(adaptive=True,adaptive_inter=True,intra_tx=True,tx_select=2,rd_zero=True,deblock_level=32,deblock_chroma=24,deblock_sharpness=2,cdef_params=PARAMS)
prior=json.loads(Path("results/adaptive-gpu-v100/report.json").read_text())
need(sha(raw)==prior["input_sha256"],"fixture identity")
n=NativeCPU(lib,G,max_frames=8,qindex=160)
v,y,l,cpu=execute(raw,(0,),n,motion,**opts)
need((sha(v),sha(y))==(prior["ivf_sha256"],prior["recon_sha256"]),"archived CPU exact")
print("CPU",json.dumps(cpu),flush=True)
runs=[]
for i in range(2):
    idle()
    n=NativeCPU(lib,G,max_frames=8,qindex=160)
    a,b,c,m=execute(raw,(0,),n,motion,cubin,gpu_adaptive=True,**opts)
    need((a,b,c)==(v,y,l),"GPU ledger and pixel exact")
    d=m["device"];need(n.calls["native_ac"]==0 and d["compact_ac"]==d["ac"]==9799 and d["launches"]==5583 and d["context_destroyed"],"dispatch parity")
    runs.append(m);print("GPU",i,json.dumps(m),flush=True)
idle()
n=NativeCPU(lib,G,max_frames=8,qindex=160)
prof=cProfile.Profile();prof.enable()
a,b,c,m=execute(raw,(0,),n,motion,cubin,gpu_adaptive=True,**opts)
prof.disable();need((a,b,c)==(v,y,l),"profile parity")
stats=pstats.Stats(prof).strip_dirs()
rows=[dict(file=k[0],line=k[1],function=k[2],calls=x[1],self_seconds=x[2],cumulative_seconds=x[3]) for k,x in stats.stats.items()]
stats.sort_stats("tottime").print_stats(25)
after=guard.gpu_snapshot(require_idle=False)
r=dict(base="760049b56d9af602221a2a0558007bea762e115b",geometry=G,frames=2,qindex=160,input_sha256=sha(raw),ivf_sha256=sha(v),recon_sha256=sha(y),cpu_ledger_exact=True,physical_cuda=True,cpu=cpu,gpu_runs=runs,profile=dict(total_seconds=stats.total_tt,metrics=m,hotspots=sorted(rows,key=lambda r:-r["self_seconds"])[:50]),initial=initial,after=after,scope=scope)
(out/"adaptive.ivf").write_bytes(v);(out/"recon.yuv").write_bytes(y)
(out/"report.json").write_text(json.dumps(r,indent=2,sort_keys=True)+"\n")
print("REPORT",json.dumps({k:v for k,v in r.items() if k!="profile"}),flush=True)
signal.setitimer(signal.ITIMER_REAL,0)
