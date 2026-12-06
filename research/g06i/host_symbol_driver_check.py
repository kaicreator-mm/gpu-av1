"""CPU/emulated-driver qualification; no device speed or CUDA execution claim."""
import argparse,cProfile,pstats,json,sys,time
from pathlib import Path
from unittest.mock import patch
from encode_cli import NativeCPU,execute,sha,need
from test_cdef import fixture,G,PARAMS
from test_adaptive_gpu import Emulator
import adaptive_gpu as gpu
p=argparse.ArgumentParser();p.add_argument("--native",type=Path,required=True);p.add_argument("--motion",type=Path,required=True);p.add_argument("--out",type=Path,required=True);p.add_argument("--mode",choices=("cpu","emulated-old","emulated-serial"),required=True);p.add_argument("--profile",action="store_true");a=p.parse_args()
a.out.mkdir(parents=True,exist_ok=False)
raw=fixture(G)*2
opts=dict(adaptive=True,adaptive_inter=True,intra_tx=True,tx_select=2,rd_zero=True,deblock_level=32,deblock_chroma=24,deblock_sharpness=2,cdef_params=PARAMS)
prior=json.loads(Path("results/adaptive-fused-v100-smoke/report.json").read_text())
need(sha(raw)==prior["input_sha256"],"fixture identity")
n=NativeCPU(a.native,G,max_frames=8,qindex=160)
prof=cProfile.Profile()
if a.profile:prof.enable()
if a.mode=="cpu":
    v,y,l,m=execute(raw,(0,),n,a.motion,**opts)
else:
    cls=Emulator
    if a.mode=="emulated-serial":
        from test_symbol_driver import SerialEmulator
        cls=SerialEmulator
    cls.native=n;cls.broken=None
    with patch.object(gpu,"Device",cls),patch.dict("os.environ",{"GPU_AV1_EXPERIMENTAL_SERIAL":"1" if a.mode=="emulated-serial" else "0"}):
        v,y,l,m=execute(raw,(0,),n,a.motion,b"emulated",gpu_adaptive=True,**opts)
    d=m["device"]
    need(n.calls["native_ac"]==0 and d["compact_ac"]==d["ac"]==9799 and d["launches"]==5583 and d["context_destroyed"],"dispatch exact")
    if a.mode=="emulated-serial":
        need(d["serial_batches"]==5583,"prepared protocol count")
if a.profile:prof.disable()
need((sha(v),sha(y))==(prior["ivf_sha256"],prior["recon_sha256"]),"archived exact")
r=dict(mode=a.mode,physical_cuda=False,geometry=G,frames=2,qindex=160,input_sha256=sha(raw),ivf_sha256=sha(v),recon_sha256=sha(y),ledger_sha256=sha(json.dumps(l,sort_keys=True,separators=(",",":")).encode()),metrics=m)
if a.profile:
    stats=pstats.Stats(prof).strip_dirs()
    rows=[dict(file=k[0],line=k[1],function=k[2],calls=x[1],self_seconds=x[2],cumulative_seconds=x[3]) for k,x in stats.stats.items()]
    r["profile"]=dict(total_seconds=stats.total_tt,hotspots=sorted(rows,key=lambda r:-r["self_seconds"])[:40])
(a.out/"report.json").write_text(json.dumps(r,indent=2,sort_keys=True)+"\n")
(a.out/"adaptive.ivf").write_bytes(v);(a.out/"recon.yuv").write_bytes(y)
print("RUN",json.dumps({k:v for k,v in r.items() if k!="profile"}),flush=True)
