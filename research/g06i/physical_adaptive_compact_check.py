"""Physical same-host compact path qualification against archived and fresh CPU results."""
import json,signal,sys
from pathlib import Path
from encode_cli import NativeCPU,execute,build,sha,need,guard,bounded_gpu
from adaptive_gpu import AdaptiveGPU
from test_adaptive_gpu import descriptor
from test_cdef import fixture,G,PARAMS
scope=bounded_gpu();initial=guard.gpu_snapshot()
out=Path(sys.argv[1]);out.mkdir()
lib,motion,cubin=build(out/"build",True,True)
n=NativeCPU(lib,G,max_frames=8,qindex=160)
d=AdaptiveGPU(cubin,n)
try:
    for size in (16,32,64):
        a=descriptor(size,160,7);b=dict(a,coeff=a["coeff"][:]);b["coeff"][1]=-7
        src=[(i*17)%256 for i in range(size*size)];pred=a["prediction"]
        vectors=[a["coeff"],b["coeff"]]
        got=d.score_candidates(size,src,pred,vectors,7)
        for actual,expect in zip(got,n.candidates([a,b])):
            need(actual["recon"]==expect["recon"] and actual["sse"]==n.sse(size,src,expect["recon"]),"physical compact exact")
except BaseException as e:d.close(e);raise
probe=d.close()
print("PHYSICAL_COMPACT",json.dumps(probe),flush=True)
raw=fixture(G)*2
prior=json.loads(Path("results/adaptive-gpu-v100/report.json").read_text())
need(sha(raw)==prior["input_sha256"],"fixture identity")
opts=dict(adaptive=True,adaptive_inter=True,intra_tx=True,tx_select=2,rd_zero=True,deblock_level=32,deblock_chroma=24,deblock_sharpness=2,cdef_params=PARAMS)
n=NativeCPU(lib,G,max_frames=8,qindex=160)
v,y,l,cpu=execute(raw,(0,),n,motion,**opts)
need((sha(v),sha(y))==(prior["ivf_sha256"],prior["recon_sha256"]),"archived CPU/decoder exact")
print("CPU",json.dumps(cpu),flush=True)
runs=[]
for i in range(2):
    guard.gpu_snapshot()
    n=NativeCPU(lib,G,max_frames=8,qindex=160)
    a,b,c,m=execute(raw,(0,),n,motion,cubin,gpu_adaptive=True,**opts)
    need((a,b,c)==(v,y,l),"physical compact CPU exact")
    d=m["device"]
    need(n.calls["native_ac"]==0 and d["compact_ac"]==d["ac"]==prior["metrics"]["device"]["ac"],"physical all compact")
    need(d["context_destroyed"] and d["launches"]==prior["metrics"]["device"]["launches"],"launch/cleanup identity")
    runs.append(m)
    print("GPU",i,json.dumps(m),flush=True)
after=guard.gpu_snapshot(require_idle=False)
r=dict(base="ff09deafdf7eeef94971429221b71f209c3b0e80",geometry=G,qindex=160,frames=2,bytes=len(v),input_sha256=sha(raw),ivf_sha256=sha(v),recon_sha256=sha(y),physical_cuda=True,cpu_ledger_exact=True,archived_cpu_and_dual_decoder_exact=True,probe=probe,cpu=cpu,gpu_runs=runs,initial=initial,after=after,scope=scope,cubin_sha256=sha(cubin),native_sha256=sha(lib.read_bytes()))
(out/"adaptive.ivf").write_bytes(v);(out/"recon.yuv").write_bytes(y)
(out/"report.json").write_text(json.dumps(r,indent=2,sort_keys=True)+"\n")
print("REPORT",json.dumps(r),flush=True)
signal.setitimer(signal.ITIMER_REAL,0)
