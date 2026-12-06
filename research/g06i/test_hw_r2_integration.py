"""Integrated existing algorithms on changing multi-GOP inputs, host only."""
import argparse,json,os,sys,subprocess,unittest
from pathlib import Path
from unittest.mock import patch
from dataclasses import replace
from encode_cli import NativeCPU,execute,need,sha
from test_cdef import G,fixture,PARAMS
from test_candidate_frontier import requests
from test_symbol_driver import SerialEmulator
from test_resident_source import ResidentEmulator
from score_scheduler import AC_SCORE,CPU,Dispatch,admit_dispatch
from candidate_frontier import validate_wave
import ac_wire as ac,adaptive_gpu as gpu

BASE={"GPU_AV1_EXPERIMENTAL_CPU_SCHEDULER":"0","GPU_AV1_CPU_WORKERS":"1",
      "GPU_AV1_EXPERIMENTAL_FRONTIER":"0","GPU_AV1_EXPERIMENTAL_COMPACT_WAVES":"0",
      "GPU_AV1_EXPERIMENTAL_CHILD_WAVES":"0","GPU_AV1_EXPERIMENTAL_RESIDENT_SOURCE":"0",
      "GPU_AV1_EXPERIMENTAL_RESOURCE_POLICY":"0","GPU_AV1_EXPERIMENTAL_SERIAL":"0",
      "GPU_AV1_PROFILE_STAGES":"0","GPU_AV1_HW_MODE":"reference"}
class IntegratedEmulator(ResidentEmulator):
    def __init__(self,cubin):
        super().__init__(cubin)
        self.hardware_profile.update(sm_count=80,warp_size=32,max_threads_per_sm=2048,shared_bytes_per_block=49152)

class Units(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.n=NativeCPU(LIB,G,qindex=160)
    def test_registered_operation(self):
        r=requests()[:1];self.assertEqual(admit_dispatch(Dispatch(CPU,r)).implementation.operation,AC_SCORE.id)
        for v in (replace(CPU,id="unknown"),replace(CPU,correctness="strategy")):
            with self.assertRaises(RuntimeError):admit_dispatch(Dispatch(v,r))
        with self.assertRaises(RuntimeError):admit_dispatch(Dispatch(CPU,requests()))
    def test_deep_trial_identity(self):
        rs=requests()[:1]
        with self.assertRaises(RuntimeError):validate_wave((replace(rs[0],trial=([1],)),),ac.scan_for,ac.validate_coeff)
    def test_exclusive_transport(self):
        IntegratedEmulator.native=self.n
        with patch.object(gpu,"Device",IntegratedEmulator),patch.dict(os.environ,dict(BASE,GPU_AV1_EXPERIMENTAL_FRONTIER="1",GPU_AV1_EXPERIMENTAL_COMPACT_WAVES="1")):
            with self.assertRaises(RuntimeError):gpu.AdaptiveGPU(b"fake",self.n)
    def test_actual_compact_serial_wave(self):
        SerialEmulator.native=self.n;SerialEmulator.broken=None
        with patch.object(gpu,"Device",SerialEmulator),patch.dict(os.environ,dict(BASE,GPU_AV1_EXPERIMENTAL_COMPACT_WAVES="1",GPU_AV1_EXPERIMENTAL_SERIAL="1")):
            d=gpu.AdaptiveGPU(b"fake",self.n);rs=requests()
            t=d.submit_score_wave(rs)
            for r in rs:
                for got,expected in zip(d.consume_score_wave(t,r),self.n.candidates([dict(size=r.size,qindex=r.qindex,ordinal=r.ordinal,coeff=list(v),prediction=list(r.pred)) for v in r.vectors])):
                    self.assertEqual(got["recon"],expected["recon"])
            m=d.close();self.assertEqual(m["serial_batches"],3);self.assertEqual(m["score_scheduler"]["groups"],3)
    def test_resident_resource_uses_resident_scratch(self):
        IntegratedEmulator.native=self.n;IntegratedEmulator.broken=None
        with patch.object(gpu,"Device",IntegratedEmulator),patch.dict(os.environ,dict(BASE,GPU_AV1_EXPERIMENTAL_FRONTIER="1",GPU_AV1_EXPERIMENTAL_RESIDENT_SOURCE="1",GPU_AV1_EXPERIMENTAL_RESOURCE_POLICY="1")):
            calls=[]
            orig=IntegratedEmulator.scratch_bound
            def spy(self,f,g,b):calls.append((f,g,b));return orig(self,f,g,b)
            with patch.object(IntegratedEmulator,"scratch_bound",spy):
                d=gpu.AdaptiveGPU(b"fake",self.n);d.close()
            self.assertIn(("adaptive_resident",1,64),calls)
    def test_failed_publication_does_not_release_source(self):
        IntegratedEmulator.native=self.n;IntegratedEmulator.broken=None
        with patch.object(gpu,"Device",IntegratedEmulator),patch.dict(os.environ,dict(BASE,GPU_AV1_EXPERIMENTAL_FRONTIER="1",GPU_AV1_EXPERIMENTAL_RESIDENT_SOURCE="1")):
            d=gpu.AdaptiveGPU(b"fake",self.n);d.begin_frame(0,True,None);d.stage_source(0,fixture(G))
            with self.assertRaises(RuntimeError):d.publish_frame(0,b"bad")
            self.assertEqual(d.source_frame.frame,0)
            with self.assertRaises(RuntimeError):d.close()
            self.assertTrue(d.source_frame.retired)

def changing_frames():
    # Four bounded structured images: move the texture independently per
    # plane and change brightness at the second GOP. Not real video.
    w,h=G;frames=[]
    for k in range(4):
        frames.append(b"".join(bytes(90+((max(0,x-k*2)//5)*7+(max(0,y-k)//7)*11+p*13+(k//2)*9)%72
             for y in range(h//s) for x in range(w//s)) for p,s in enumerate((1,2,2))))
    need(len(set(frames))==4,"distinct input frames")
    return b"".join(frames)

def smoke(lib,motion,out,bin_dir):
    out.mkdir(parents=True,exist_ok=False);raw=changing_frames();keys=(0,2)
    opts=dict(adaptive=True,adaptive_inter=True,intra_tx=True,tx_select=2,rd_zero=True,
              deblock_level=32,deblock_chroma=24,deblock_sharpness=2,cdef_params=PARAMS)
    modes=[
      ("cpu_reference",{},False),
      ("cpu_scheduled",{"GPU_AV1_EXPERIMENTAL_CPU_SCHEDULER":"1","GPU_AV1_EXPERIMENTAL_CHILD_WAVES":"1"},False),
      ("compact_serial_wave",{"GPU_AV1_EXPERIMENTAL_COMPACT_WAVES":"1","GPU_AV1_EXPERIMENTAL_CHILD_WAVES":"1","GPU_AV1_EXPERIMENTAL_SERIAL":"1"},True),
      ("resident_resource",{"GPU_AV1_EXPERIMENTAL_FRONTIER":"1","GPU_AV1_EXPERIMENTAL_CHILD_WAVES":"1","GPU_AV1_EXPERIMENTAL_RESIDENT_SOURCE":"1","GPU_AV1_EXPERIMENTAL_RESOURCE_POLICY":"1","GPU_AV1_PROFILE_STAGES":"1"},True)]
    runs=[];expected=None
    for mode,flags,isgpu in modes:
        n=NativeCPU(lib,G,max_frames=8,qindex=176,hardware_mode="reference")
        emu=SerialEmulator if mode=="compact_serial_wave" else IntegratedEmulator
        emu.native=n;emu.broken=None
        with patch.dict(os.environ,dict(BASE,**flags)),patch.object(gpu,"Device",emu):
            v,y,l,m=execute(raw,keys,n,motion,b"fake" if isgpu else None,gpu_adaptive=isgpu,**opts)
        if expected is None:expected=(v,y,l)
        need(expected==(v,y,l),"integrated exact codec parity")
        if isgpu:
            d=m["device"];need(n.calls["native_ac"]==0 and d["context_destroyed"] and d["buffer_transaction"]["completed"]==d["launches"],"GPU candidate and cleanup")
            need(d["frame_epoch"]["published"]==4 and d["frame_epoch"]["last_epoch"]==3,"frame epochs")
            if mode=="compact_serial_wave":need(d["serial_batches"]==d["launches"] and d["score_scheduler"]["child_groups"]>0,"serial scheduler coverage")
            else:
                need(d["resident_source"]["uploads"]==4 and d["resident_source"]["retired"],"resident lifecycle")
                need(d["stage_timing"]["count"]==d["launches"] and d["score_scheduler"]["observations"]["identity"]["kind"]=="emulated_cuda_host","labeled timing")
        runs.append(dict(mode=mode,metrics=m))
        print("RUN",mode,"wall_ms",m["wall_ms"],"launches",m["device"]["launches"] if isgpu else None,flush=True)
    a,b=(x["metrics"]["device"] for x in runs[2:])
    c=runs[1]["metrics"]["score_scheduler"]["wave"]
    for k in ("waves","groups","candidates","child_groups"):need(c[k]==a["score_scheduler"][k]==b["score_scheduler"][k],"same integrated wave work")
    need(a["ac"]==b["ac"] and b["launches"]<a["launches"],"safe integrated batching")
    need([f["generation"] for f in l["frames"]]==[1,1,2,2],"key generation")
    f=out/"integrated.ivf";f.write_bytes(v)
    for exe,args,suf in [("aomdec",["--i420","--rawvideo","--threads=1","-o",str(f)+".aom",str(f)],"aom"),("dav1d",["-q","--threads","1","--strict","1","--muxer","yuv","-i",str(f),"-o",str(f)+".dav"],"dav")]:
        run=subprocess.run([str(bin_dir/exe)]+args,capture_output=True,timeout=30)
        need(run.returncode==0,(exe,run.stderr.decode(errors="replace")))
        need(Path(str(f)+"."+suf).read_bytes()==y,"decoder "+exe)
    r=dict(physical_cuda=False,geometry=G,frames=4,qindex=176,keys=keys,input_sha256=sha(raw),ivf_sha256=sha(v),recon_sha256=sha(y),
           ledger_sha256=sha(json.dumps(l,sort_keys=True,separators=(",",":")).encode()),bytes=len(v),runs=runs,dual_decoder_exact=True)
    (out/"report.json").write_text(json.dumps(r,indent=2,sort_keys=True)+"\n")
    print("REPORT",json.dumps(dict(bytes=len(v),waves=c["waves"],groups=c["groups"],scheduled_ac=c["candidates"],all_ac=b["ac"],serial=a["launches"],resident=b["launches"],upload_inline=a["upload_bytes"],upload_resident=b["upload_bytes"])),flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--native",type=Path,required=True);p.add_argument("--motion",type=Path);p.add_argument("--out",type=Path);p.add_argument("--bin-dir",type=Path)
    a=p.parse_args()
    if a.out:smoke(a.native,a.motion,a.out,a.bin_dir)
    else:LIB=a.native;unittest.main(argv=[sys.argv[0]],verbosity=2)
