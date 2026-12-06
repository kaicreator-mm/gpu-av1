"""Actual codec source-residency transport, host-emulated CUDA only."""
import argparse,ctypes as C,json,struct,subprocess,sys,unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from encode_cli import NativeCPU,execute,need,sha
from test_candidate_frontier import FrontierEmulator,requests
from test_fractional_batch_units import FakeDevice
from test_cdef import G,fixture,PARAMS
from resident_source import SourceFrame
import adaptive_gpu as gpu,ac_wire as ac,inverse_cli as abi

class ResidentEmulator(FrontierEmulator):
    def invoke(self,f,g,b,args,stream):
        if f!="adaptive_resident":return super().invoke(f,g,b,args,stream)
        FakeDevice.invoke(self,f,g,b,args,stream)
        assert 1<=g<=6 and b==64 and len(args)==4
        if self.broken=="launch":raise RuntimeError("injected launch")
        inp,out,count,frame=[a.value for a in args]
        assert count==g
        raw=self.content[inp];source=self.content[frame]
        ds=[];pixels=[];offsets=[]
        for i in range(g):
            off,k,c,dst,src_off,stride=struct.unpack_from("<6I",raw,24*i)
            n,q=struct.unpack_from("<ii",raw,off)
            assert 0<=k<c<=2 and n in (16,32,64) and stride>=n
            coeff=[0]*min(n,32)**2
            for pos,v in zip(ac.scan_for(n),struct.unpack_from("<16i",raw,off+8+64*k)):coeff[pos]=v
            p=off+8+64*c
            pred=raw[p:p+n*n]
            src=b"".join(source[src_off+j*stride:src_off+j*stride+n] for j in range(n))
            assert len(src)==len(pred)==n*n
            ds.append(dict(size=n,qindex=q,ordinal=i,coeff=coeff,prediction=list(pred)))
            pixels.append(src);offsets.append(dst)
        buf=C.create_string_buffer(g*abi.OUT*4)
        assert self.native.inverse(abi.packed(ds),buf,g,1)==0
        result=bytearray(offsets[-1]+12+len(pixels[-1]))
        for i,(dst,src) in enumerate(zip(offsets,pixels)):
            ticket,e=struct.unpack_from("<ii",buf.raw,i*abi.OUT*4)
            rec=struct.unpack_from("<"+"i"*len(src),buf.raw,(i*abi.OUT+5122)*4)
            sse=sum((a-b)**2 for a,b in zip(src,rec)) if not e else -1
            struct.pack_into("<iii",result,dst,ticket,e,sse)
            if not e:result[dst+12:dst+12+len(src)]=bytes(rec)
        if self.broken=="identity":struct.pack_into("<i",result,offsets[-1],999)
        self.content[out]=bytes(result)

def frame_requests(raw,frame=0):
    w,h=G;rs=[]
    for r in requests():
        p=r.plane;n=r.size;stride=w if p==0 else w//2
        base=0 if p==0 else w*h+(p-1)*w*h//4
        step=32 if p==0 else 16
        off=base+r.y*step*stride+r.x*step
        src=b"".join(raw[off+j*stride:off+j*stride+n] for j in range(n))
        rs.append(replace(r,frame=frame,src=src,trial=(64,(0,0)),reference_epoch=frame-1))
    return tuple(rs)

class Units(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.n=NativeCPU(LIB,G,qindex=160)
    def setUp(self):
        ResidentEmulator.native=self.n;ResidentEmulator.broken=None
        self.p=patch.object(gpu,"Device",ResidentEmulator);self.p.start();self.addCleanup(self.p.stop)
        self.e=patch.dict("os.environ",{"GPU_AV1_EXPERIMENTAL_FRONTIER":"1","GPU_AV1_EXPERIMENTAL_RESIDENT_SOURCE":"1","GPU_AV1_EXPERIMENTAL_CHILD_WAVES":"0","GPU_AV1_EXPERIMENTAL_RESOURCE_POLICY":"0","GPU_AV1_EXPERIMENTAL_SERIAL":"0","GPU_AV1_PROFILE_STAGES":"0"});self.e.start();self.addCleanup(self.e.stop)
    def test_source_epoch_and_region(self):
        raw=fixture(G);s=SourceFrame(G);rs=frame_requests(raw)
        s.begin(0,raw,lambda x:None)
        for r in rs:s.region(r)
        with self.assertRaises(RuntimeError):s.region(replace(rs[0],frame=1))
        with self.assertRaises(RuntimeError):s.region(replace(rs[0],x=G[0]))
        with self.assertRaises(RuntimeError):s.region(replace(rs[0],src=bytes(v^255 for v in rs[0].src)))
        with self.assertRaises(RuntimeError):s.begin(0,raw,lambda x:None)
        s.finish(0)
        with self.assertRaises(RuntimeError):s.region(rs[0])
        s.begin(1,raw,lambda x:None);s.finish(1);s.retire(True)
        self.assertTrue(s.report()["retired"])
    def test_actual_mixed_and_singleton(self):
        raw=fixture(G);rs=frame_requests(raw);d=gpu.AdaptiveGPU(b"fake",self.n)
        d.begin_frame(0,True,None);d.stage_source(0,raw)
        for group in (rs,rs[:1]):
            token=d.submit_score_wave(group)
            for r in group:
                got=d.consume_score_wave(token,r)
                expected=self.n.candidates([dict(size=r.size,qindex=r.qindex,ordinal=r.ordinal,coeff=list(v),prediction=list(r.pred)) for v in r.vectors])
                for a,b in zip(got,expected):
                    self.assertEqual(a["recon"],b["recon"])
                    self.assertEqual(a["sse"],self.n.byte_sse(r.size,r.src,b["recon"]))
        d.publish_frame(0,raw);m=d.close()
        self.assertEqual(m["resident_source"]["uploads"],1);self.assertEqual(m["resident_source"]["groups"],4)
        self.assertEqual(m["launches"],2);self.assertEqual(m["device_bytes"],114728+len(raw))
    def test_child_offset(self):
        raw=fixture(G);s=SourceFrame(G);s.begin(0,raw,lambda x:None)
        r=frame_requests(raw)[0]
        x,y,n=2*32+16,3*32+16,16
        src=b"".join(raw[(y+j)*G[0]+x:(y+j)*G[0]+x+n] for j in range(n))
        child=replace(r,x=4,y=6,size=n,child=(1,1,64),src=src)
        self.assertEqual(s.region(child),(y*G[0]+x,G[0]))
    def test_failure_poison(self):
        raw=fixture(G);d=gpu.AdaptiveGPU(b"fake",self.n);d.begin_frame(0,True,None);d.stage_source(0,raw)
        ResidentEmulator.broken="identity"
        with self.assertRaises(RuntimeError):d.submit_score_wave(frame_requests(raw))
        self.assertTrue(d.failed);self.assertEqual(d.wave.pending,())
        with self.assertRaises(RuntimeError):d.close()
        self.assertTrue(d.source_frame.retired)
    def test_no_staged_source(self):
        d=gpu.AdaptiveGPU(b"fake",self.n)
        with self.assertRaises(RuntimeError):d.submit_score_wave(frame_requests(fixture(G)))
        self.assertEqual(d.d.launches,0)
        with self.assertRaises(RuntimeError):d.close()
    def test_policy_guard(self):
        with patch.dict("os.environ",{"GPU_AV1_EXPERIMENTAL_FRONTIER":"0"}):
            with self.assertRaises(RuntimeError):gpu.AdaptiveGPU(b"fake",self.n)

def smoke(lib,motion,out,bin_dir):
    out.mkdir(parents=True,exist_ok=False);raw=fixture(G)*2
    opts=dict(adaptive=True,adaptive_inter=True,intra_tx=True,tx_select=2,rd_zero=True,deblock_level=32,deblock_chroma=24,deblock_sharpness=2,cdef_params=PARAMS)
    runs=[];expected=None
    for mode in ("cpu","inline","resident"):
        n=NativeCPU(lib,G,max_frames=8,qindex=160)
        isgpu=mode!="cpu"
        ResidentEmulator.native=n;ResidentEmulator.broken=None
        with patch.object(gpu,"Device",ResidentEmulator),patch.dict("os.environ",{
            "GPU_AV1_EXPERIMENTAL_CPU_SCHEDULER":"0","GPU_AV1_EXPERIMENTAL_FRONTIER":str(int(isgpu)),
            "GPU_AV1_EXPERIMENTAL_CHILD_WAVES":str(int(isgpu)),"GPU_AV1_EXPERIMENTAL_RESIDENT_SOURCE":str(int(mode=="resident")),
            "GPU_AV1_EXPERIMENTAL_RESOURCE_POLICY":"0","GPU_AV1_EXPERIMENTAL_SERIAL":"0","GPU_AV1_PROFILE_STAGES":"1"}):
            v,y,l,m=execute(raw,(0,),n,motion,b"fake" if isgpu else None,gpu_adaptive=isgpu,**opts)
        if expected is None:expected=(v,y,l)
        need(expected==(v,y,l),"resident codec parity")
        if isgpu:need(n.calls["native_ac"]==0,"unexpected CPU AC fallback")
        runs.append(dict(mode=mode,metrics=m))
        print("RUN",mode,json.dumps(m),flush=True)
    a,b=(r["metrics"]["device"] for r in runs[1:])
    need(a["ac"]==b["ac"]==9799 and a["launches"]==b["launches"]==2502,"same score work")
    need(b["resident_source"]["uploads"]==2 and b["resident_source"]["groups"]==5343,"resident coverage")
    need(b["resident_source"]["retired"] and b["resident_source"]["active"] is None,"resident cleanup")
    need(b["upload_bytes"]<a["upload_bytes"],"net upload saving")
    need(b["download_bytes"]==a["download_bytes"],"same output bytes")
    prior=json.loads((Path(__file__).parent/"results/hw-r2-slice03-smoke/report.json").read_text())
    need((sha(v),sha(y))==(prior["ivf_sha256"],prior["recon_sha256"]),"historical exact")
    f=out/"resident.ivf";f.write_bytes(v)
    for exe,args,suf in [("aomdec",["--i420","--rawvideo","--threads=1","-o",str(f)+".aom",str(f)],"aom"),("dav1d",["-q","--threads","1","--strict","1","--muxer","yuv","-i",str(f),"-o",str(f)+".dav"],"dav")]:
        p=subprocess.run([str(bin_dir/exe)]+args,capture_output=True,timeout=30)
        need(p.returncode==0,(exe,p.stderr.decode(errors="replace")))
        need(Path(str(f)+"."+suf).read_bytes()==y,"decoder "+exe)
    r=dict(physical_cuda=False,geometry=G,frames=2,qindex=160,input_sha256=sha(raw),ivf_sha256=sha(v),recon_sha256=sha(y),
           ledger_sha256=sha(json.dumps(l,sort_keys=True,separators=(",",":")).encode()),bytes=len(v),runs=runs,dual_decoder_exact=True)
    (out/"report.json").write_text(json.dumps(r,indent=2,sort_keys=True)+"\n")
    print("REPORT",json.dumps(dict(upload_before=a["upload_bytes"],upload_after=b["upload_bytes"],download=b["download_bytes"],resident=b["resident_source"])),flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--native",type=Path,required=True);p.add_argument("--motion",type=Path);p.add_argument("--out",type=Path);p.add_argument("--bin-dir",type=Path)
    a=p.parse_args()
    if a.out:smoke(a.native,a.motion,a.out,a.bin_dir)
    else:LIB=a.native;unittest.main(argv=[sys.argv[0]],verbosity=2)
