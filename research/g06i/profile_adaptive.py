import cProfile,pstats,json,signal,sys
from pathlib import Path
from encode_cli import NativeCPU,execute,build,sha,need,guard,bounded_gpu
from test_cdef import fixture,G,PARAMS
scope=bounded_gpu();guard.gpu_snapshot()
out=Path(sys.argv[1]);out.mkdir()
lib,motion,cubin=build(out/"build",True,True)
raw=fixture(G)*2
opts=dict(adaptive=True,adaptive_inter=True,intra_tx=True,tx_select=2,rd_zero=True,deblock_level=32,deblock_chroma=24,deblock_sharpness=2,cdef_params=PARAMS)
n=NativeCPU(lib,G,max_frames=8,qindex=160)
prof=cProfile.Profile();prof.enable()
v,y,l,m=execute(raw,(0,),n,motion,cubin,gpu_adaptive=True,**opts)
prof.disable()
prior=json.loads(Path("results/adaptive-gpu-v100/report.json").read_text())
need((sha(v),sha(y))==(prior["ivf_sha256"],prior["recon_sha256"]),"profile fixture exact")
prof.dump_stats(str(out/"profile.pstats"))
stats=pstats.Stats(prof)
stats.strip_dirs().sort_stats("tottime").print_stats(40)
stats.sort_stats("cumtime").print_stats(30)
rows=[dict(file=k[0],line=k[1],function=k[2],calls=v[1],self_seconds=v[2],cumulative_seconds=v[3]) for k,v in stats.stats.items()]
(out/"profile.json").write_text(json.dumps(dict(total_seconds=stats.total_tt,metrics=m,hotspots=sorted(rows,key=lambda r:-r["self_seconds"])[:50],ivf_sha256=sha(v),recon_sha256=sha(y)),indent=2,sort_keys=True)+"\n")
print("PROFILE_COMPLETE",m["wall_ms"],flush=True)
guard.gpu_snapshot(require_idle=False)
signal.setitimer(signal.ITIMER_REAL,0)
