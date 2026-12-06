import json,signal,sys,time
from pathlib import Path
from encode_cli import NativeCPU,execute,build,sha,need,guard,bounded_gpu
from adaptive_gpu import AdaptiveGPU
from test_adaptive_gpu import descriptor
from test_cdef import fixture,G,PARAMS
import check_wire
scope=bounded_gpu();initial=guard.gpu_snapshot()
out=Path(sys.argv[1]);out.mkdir()
lib,motion,cubin=build(out/"build",True,True)
n=NativeCPU(lib,G,max_frames=8,qindex=160)
d=AdaptiveGPU(cubin,n)
try:
    for sizes in ((16,64),(32,16),(64,32)):
        a=[descriptor(s,160,7) for s in sizes]
        need(d.candidates(a)==n.candidates(a),"physical mixed transform exact")
    a=[descriptor(16,160,5,True),descriptor(32,160,5)]
    need(d.candidates(a)==n.candidates(a),"physical DC/AC parity")
except BaseException as e:d.close(e);raise
m=d.close();need(m["context_destroyed"] and m["ac"]==7,"mixed size receipt")
print("PHYSICAL_MIXED",json.dumps(m),flush=True)
before=guard.gpu_snapshot()
raw=fixture(G);src=raw+raw
prior=json.loads(Path("results/adaptive-gpu-emulated-smoke/report.json").read_text())
need(sha(src)==prior["input_sha256"],"fixture identity")
opts=dict(adaptive=True,adaptive_inter=True,intra_tx=True,tx_select=2,rd_zero=True,deblock_level=32,deblock_chroma=24,deblock_sharpness=2,cdef_params=PARAMS)
n=NativeCPU(lib,G,max_frames=8,qindex=160)
v,y,l,metrics=execute(src,(0,),n,motion,cubin,gpu_adaptive=True,**opts)
need((sha(v),sha(y))==(prior["ivf_sha256"],prior["recon_sha256"]),"archived CPU/decoder exact")
need(n.calls["native_ac"]==0,"no native AC fallback")
d=metrics["device"]
need(d["context_destroyed"] and d["ac"]==prior["dispatch"]["ac"] and d["launches"]==prior["dispatch"]["launches"],"device dispatch identity")
after=guard.gpu_snapshot(require_idle=False)
r=dict(source_head="6509ac6fcb1bc7058a1418436e60a577670c7231",geometry=G,qindex=160,frames=2,bytes=len(v),input_sha256=sha(src),ivf_sha256=sha(v),recon_sha256=sha(y),physical_cuda=True,archived_cpu_and_dual_decoder_exact=True,mixed_size=m,metrics=metrics,initial=initial,before=before,after=after,scope=scope,cubin_sha256=sha(cubin),native_sha256=sha(lib.read_bytes()))
(out/"adaptive.ivf").write_bytes(v);(out/"report.json").write_text(json.dumps(r,indent=2,sort_keys=True)+"\n")
print("PHYSICAL_REPORT",json.dumps(r),flush=True)
signal.setitimer(signal.ITIMER_REAL,0)
