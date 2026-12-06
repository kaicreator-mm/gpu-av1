"""Idle V100 only: same-cubin ABBA and separate stage measurements."""
import argparse,json,os,signal,statistics,time
from pathlib import Path
from unittest.mock import patch
from encode_cli import NativeCPU,execute,build,sha,need,guard,bounded_gpu
from test_cdef import fixture,G,PARAMS

def idle():
    for attempt in range(6):
        try:return guard.gpu_snapshot()
        except RuntimeError as e:
            if "compute_apps=[]" not in str(e) or "memory=3MiB" not in str(e) or attempt==5:raise
            time.sleep(1)

def main():
    p=argparse.ArgumentParser();p.add_argument("out",type=Path);m=p.add_mutually_exclusive_group();m.add_argument("--child",action="store_true",help="compare root-only vs root+child waves");m.add_argument("--resident",action="store_true",help="compare inline vs source-resident root+child waves");m.add_argument("--small",action="store_true",help="after S09 physical pass, compare generic vs small resident score");a=p.parse_args()
    scope=bounded_gpu();initial=idle()
    a.out.mkdir(parents=True,exist_ok=False)
    lib,motion,cubin=build(a.out/"build",True,True)
    raw=fixture(G)*2
    prior=json.loads((Path(__file__).parent/"results/hw-r1-slice02-smoke/report.json").read_text())
    need(sha(raw)==prior["input_sha256"],"fixture identity")
    opts=dict(adaptive=True,adaptive_inter=True,intra_tx=True,tx_select=2,rd_zero=True,
              deblock_level=32,deblock_chroma=24,deblock_sharpness=2,cdef_params=PARAMS)
    runs=[];expected=None
    for newer,timing in ((False,False),(True,False),(True,False),(False,False),(False,True),(True,True)):
        idle()
        frontier=a.small or a.resident or a.child or newer
        child=a.small or a.resident or (a.child and newer)
        resident=a.small or (a.resident and newer)
        small=a.small and newer
        with patch.dict(os.environ,{"GPU_AV1_EXPERIMENTAL_FRONTIER":str(int(frontier)),
                                    "GPU_AV1_EXPERIMENTAL_CHILD_WAVES":str(int(child)),
                                    "GPU_AV1_EXPERIMENTAL_RESIDENT_SOURCE":str(int(resident)),
                                    "GPU_AV1_EXPERIMENTAL_RESOURCE_POLICY":"0",
                                    "GPU_AV1_EXPERIMENTAL_SMALL_SCORE":str(int(small)),
                                    "GPU_AV1_CPU_PROJECTION":"reference",
                                    "GPU_AV1_EXPERIMENTAL_CPU_SCHEDULER":"0",
                                    "GPU_AV1_EXPERIMENTAL_SERIAL":"0",
                                    "GPU_AV1_PROFILE_STAGES":str(int(timing)),
                                    "GPU_AV1_HW_MODE":"reference"}):
            n=NativeCPU(lib,G,max_frames=8,qindex=160)
            v,y,l,m=execute(raw,(0,),n,motion,cubin,gpu_adaptive=True,**opts)
        if expected is None:expected=(v,y,l)
        need(expected==(v,y,l),"frontier physical parity")
        need((sha(v),sha(y))==(prior["ivf_sha256"],prior["recon_sha256"]),"archived exact")
        d=m["device"]
        need(n.calls["native_ac"]==0 and d["ac"]==9799 and d["context_destroyed"],"physical candidate/cleanup")
        need(d["launches"]==(2502 if child else 4603 if frontier else 5583),"physical launch count")
        if child:need(d["score_scheduler"]["child_candidates"]==6690,"physical child coverage")
        if resident:need(d["resident_source"]["uploads"]==2 and d["resident_source"]["groups"]==5343 and d["resident_source"]["retired"],"physical source residency")
        if small:need(d["small_ac"]==9295 and d["small_batches"]==2390 and d["small_generic_ac"]==504,"physical small score coverage")
        if timing:need(d["stage_timing"]["count"]==d["launches"],"physical stage count")
        runs.append(dict(frontier=frontier,child=child,resident=resident,small=small,instrumented=timing,metrics=m))
        print("RUN",json.dumps(runs[-1]),flush=True)
    r=dict(physical_cuda=True,initial=initial,after=guard.gpu_snapshot(require_idle=False),scope=scope,
           geometry=G,frames=2,qindex=160,input_sha256=sha(raw),ivf_sha256=sha(v),recon_sha256=sha(y),
           ledger_sha256=sha(json.dumps(l,sort_keys=True,separators=(",",":")).encode()),
           cubin_sha256=sha(cubin),runs=runs)
    (a.out/"frontier.ivf").write_bytes(v);(a.out/"recon.yuv").write_bytes(y)
    (a.out/"report.json").write_text(json.dumps(r,indent=2,sort_keys=True)+"\n")
    signal.setitimer(signal.ITIMER_REAL,0)
if __name__=="__main__":main()
