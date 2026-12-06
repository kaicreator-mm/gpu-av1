import json,signal,sys
from pathlib import Path
from encode_cli import NativeCPU,execute,sha,need,guard,bounded_gpu
from stream_cli import stream
from test_cdef import fixture,G,PARAMS
scope=bounded_gpu();initial=guard.gpu_snapshot()
root=Path(sys.argv[1]);prior=json.loads((root/"report.json").read_text())
lib=root/"build/native.so";motion=root/"build/motion.so";cubin=(root/"build/search.cubin").read_bytes()
need(sha(cubin)==prior["cubin_sha256"],"cubin identity")
raw=fixture(G)*2
need(sha(raw)==prior["input_sha256"],"fixture identity")
opts=dict(adaptive=True,adaptive_inter=True,intra_tx=True,tx_select=2,rd_zero=True,deblock_level=32,deblock_chroma=24,deblock_sharpness=2,cdef_params=PARAMS)
n=NativeCPU(lib,G,max_frames=8,qindex=160)
v,y,l,metrics=execute(raw,(0,),n,motion,**opts)
need((sha(v),sha(y))==(prior["ivf_sha256"],prior["recon_sha256"]),"same-host CPU exact")
print("SAME_HOST_CPU",json.dumps(metrics),flush=True)
inp=root/"input.yuv";inp.write_bytes(raw)
n=NativeCPU(lib,G,max_frames=8,qindex=160)
before=guard.gpu_snapshot()
report=stream(inp,root/"stream",G,3,n,motion,cubin,gpu_adaptive=True,**opts)
need((root/"stream/output.ivf").read_bytes()==v,"actual GPU stream IVF")
need((root/"stream/recon.yuv").read_bytes()==y,"actual GPU stream recon")
need(n.calls["native_ac"]==0,"GPU stream native AC fallback")
after=guard.gpu_snapshot(require_idle=False)
r=dict(scope=scope,initial=initial,before=before,after=after,cpu=metrics,physical_gpu_wall_ms=prior["metrics"]["wall_ms"],stream=report,stream_exact=True,ivf_sha256=sha(v),recon_sha256=sha(y))
(root/"comparison.json").write_text(json.dumps(r,indent=2,sort_keys=True)+"\n")
print("COMPARISON",json.dumps(r),flush=True)
signal.setitimer(signal.ITIMER_REAL,0)
