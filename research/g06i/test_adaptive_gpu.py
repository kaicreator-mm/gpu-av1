"""Host protocol and full adaptive encode with a CPU-emulated CUDA driver.

This is not a CUDA device execution claim. The fake uses the exact native
inverse ABI to check scheduler identity, transport, allocation and failure.
"""
import argparse,ctypes as C,json,struct,subprocess,sys,unittest
from pathlib import Path
from unittest.mock import patch
from encode_cli import NativeCPU,execute,sha,need
import adaptive_gpu as gpu
import inverse_cli as abi
import ac_wire as ac
from test_fractional_batch_units import FakeDevice
from test_cdef import fixture,G,PARAMS
import check_wire
class Emulator(FakeDevice):
    native=None
    broken=None
    instances=[]
    def __init__(self,cubin):
        super().__init__(cubin);self.instances.append(self)
    def invoke(self,f,g,b,args,stream):
        assert f in ("inverse_blocks","adaptive_score") and 1<=g<=2 and b==64 and args[2].value==g
        super().invoke(f,g,b,args,stream)
        if self.broken=="launch":raise RuntimeError("injected dispatch failure")
        inp,out=args[0].value,args[1].value
        raw=self.content[inp]
        if f=="adaptive_score":
            n,q=struct.unpack_from("<ii",raw);stride=12+n*n
            offset=8+64*g;assert len(raw)==offset+2*n*n
            src=raw[offset:offset+n*n];pred=raw[offset+n*n:]
            ds=[]
            for i in range(g):
                coeff=[0]*min(n,32)**2
                for pos,v in zip(ac.scan_for(n),struct.unpack_from("<16i",raw,8+64*i)):coeff[pos]=v
                ds.append(dict(size=n,qindex=q,ordinal=i,coeff=coeff,prediction=list(pred)))
            buf=C.create_string_buffer(g*abi.OUT*4)
            assert self.native.inverse(abi.packed(ds),buf,g,1)==0
            result=bytearray(g*stride)
            for i in range(g):
                ticket,e=struct.unpack_from("<ii",buf.raw,i*abi.OUT*4)
                rec=struct.unpack_from("<"+"i"*(n*n),buf.raw,(i*abi.OUT+5122)*4)
                sse=sum((a-b)**2 for a,b in zip(src,rec)) if not e else -1
                struct.pack_into("<iii",result,i*stride,ticket,e,sse)
                if not e:result[i*stride+12:(i+1)*stride]=bytes(rec)
            if self.broken=="identity":struct.pack_into("<i",result,0,999)
            if self.broken=="sse":struct.pack_into("<i",result,8,-2)
            self.content[out]=bytes(result);return
        assert len(raw)==g*abi.IN*4
        buf=C.create_string_buffer(g*abi.OUT*4)
        assert self.native.inverse(raw,buf,g,1)==0
        result=bytearray(buf.raw)
        if self.broken=="identity":struct.pack_into("<i",result,0,999)
        self.content[out]=bytes(result)
    def download(self,p,n):
        data=super().download(p,n)
        return data[:-1] if self.broken=="short" else data
def descriptor(n,q,ordinal,dc_only=False):
    coeff=[0]*min(n,32)**2;coeff[0]=8
    if not dc_only:coeff[ac.scan_for(n)[1]]=3;coeff[ac.scan_for(n)[4]]=-2
    return dict(size=n,qindex=q,ordinal=ordinal,coeff=coeff,prediction=[(64+i%128) for i in range(n*n)])
class Units(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.n=NativeCPU(LIB,G,max_frames=8,qindex=160)
    def setUp(self):
        Emulator.native=self.n;Emulator.broken=None;Emulator.instances=[]
        self.p=patch.object(gpu,"Device",Emulator);self.p.start();self.addCleanup(self.p.stop)
    def test_mixed_sizes_tickets(self):
        d=gpu.AdaptiveGPU(b"fake",self.n)
        for ns in ((16,64),(32,16)):
            a=[descriptor(n,160,7) for n in ns]
            self.assertEqual(d.candidates(a),self.n.candidates(a))
        a=[descriptor(16,160,5,True),descriptor(32,160,5)]
        self.assertEqual(d.candidates(a),self.n.candidates(a))
        m=d.close()
        self.assertEqual(m["ac"],5);self.assertEqual(m["dc"],1)
        self.assertEqual(m["by_size"],{16:2,32:2,64:1})
        self.assertEqual(m["launches"],3);self.assertEqual(m["upload_bytes"],5*abi.IN*4)
        self.assertEqual(m["download_bytes"],5*abi.OUT*4)
        self.assertEqual(len(d.d.buffers),2);self.assertTrue(m["context_destroyed"])
        self.assertLessEqual(m["device_plus_scratch"],128*1024*1024)
    def test_compact_score(self):
        d=gpu.AdaptiveGPU(b"fake",self.n)
        uploaded=downloaded=0
        for n in (16,32,64):
            a=descriptor(n,160,7);b=dict(a,coeff=a["coeff"][:]);b["coeff"][ac.scan_for(n)[1]]=-7
            pred=a["prediction"];src=[(i*17)%256 for i in range(n*n)]
            expect=self.n.candidates([a,b])
            got=d.score_candidates(n,src,pred,[a["coeff"],b["coeff"]],7)
            for x,y in zip(got,expect):
                self.assertEqual(x["recon"],y["recon"])
                self.assertEqual(x["sse"],self.n.sse(n,src,y["recon"]))
            uploaded+=8+128+2*n*n;downloaded+=2*(12+n*n)
        m=d.close();self.assertEqual(m["compact_ac"],6);self.assertEqual(m["compact_batches"],3)
        self.assertEqual(m["upload_bytes"],uploaded);self.assertEqual(m["download_bytes"],downloaded)
    def test_compact_fail_closed(self):
        a=descriptor(16,160,0)
        for kind in ("identity","short","launch","sse"):
            Emulator.broken=kind;d=gpu.AdaptiveGPU(b"fake",self.n)
            with self.assertRaises(RuntimeError):d.score_candidates(16,a["prediction"],a["prediction"],[a["coeff"]],0)
            self.assertTrue(d.failed)
            with self.assertRaises(RuntimeError):d.close()
            self.assertTrue(d.d.context_destroyed)
    def test_dc_no_launch(self):
        d=gpu.AdaptiveGPU(b"fake",self.n)
        a=[descriptor(64,160,0,True)]
        self.assertEqual(d.candidates(a),self.n.candidates(a))
        self.assertEqual(d.close()["launches"],0)
    def test_fail_closed(self):
        for kind in ("identity","short","launch"):
            Emulator.broken=kind;d=gpu.AdaptiveGPU(b"fake",self.n)
            with self.assertRaises(RuntimeError):d.candidates([descriptor(32,160,0)])
            self.assertTrue(d.failed)
            with self.assertRaises(RuntimeError):d.candidates([descriptor(32,160,0)])
            with self.assertRaises(RuntimeError):d.close()
            self.assertTrue(d.d.context_destroyed)
    def test_guard(self):
        for opts in (dict(gpu_adaptive=True),dict(gpu_adaptive=True,cubin=b"fake",adaptive=True),dict(gpu_adaptive=True,cubin=b"fake",adaptive=True,adaptive_inter=True,batch=True)):
            with self.assertRaises(RuntimeError):execute(None,None,None,None,**opts)
        d=gpu.AdaptiveGPU(b"fake",self.n)
        with self.assertRaises(RuntimeError):d.candidates([descriptor(32,128,0)])
        self.assertEqual(d.d.launches,0)
        with self.assertRaises(RuntimeError):d.close()
def smoke(lib,motion,out,bin_dir):
    out.mkdir(parents=True,exist_ok=False)
    raw=fixture(G);src=raw+raw
    opts=dict(adaptive=True,adaptive_inter=True,intra_tx=True,tx_select=2,rd_zero=True,deblock_level=32,deblock_chroma=24,deblock_sharpness=2,cdef_params=PARAMS)
    cpu=NativeCPU(lib,G,max_frames=8,qindex=160)
    v,y,l,_=execute(src,(0,),cpu,motion,**opts)
    n=NativeCPU(lib,G,max_frames=8,qindex=160);Emulator.native=n
    with patch.object(gpu,"Device",Emulator):
        a,b,c,m=execute(src,(0,),n,motion,b"emulated",gpu_adaptive=True,**opts)
    need((a,b)==(v,y),"emulated GPU versus CPU stream/recon")
    need(c==l,"decision ledger exact")
    d=m["device"];need(d["ac"]>0 and all(d["by_size"].values()),"actual mixed-size AC dispatch")
    need(n.calls["native_ac"]==0,"no AC fallback through native candidate API")
    need(d["compact_ac"]==d["ac"],"all adaptive AC use compact path")
    rec,_,_=check_wire.parse(a,"motion",lambda b:cpu.candidates([b])[0],G,max_frames=8,qindex=160,**{k:v for k,v in opts.items() if k!="rd_zero"})
    need(rec==b,"parser")
    f=out/"adaptive.ivf";f.write_bytes(a)
    for exe,args,suf in [("aomdec",["--i420","--rawvideo","--threads=1","-o",str(f)+".aom",str(f)],"aom"),("dav1d",["-q","--threads","1","--strict","1","--muxer","yuv","-i",str(f),"-o",str(f)+".dav"],"dav")]:
        p=subprocess.run([str(bin_dir/exe)]+args,capture_output=True,timeout=30)
        need(p.returncode==0,(exe,p.stderr.decode(errors="replace")))
        need(Path(str(f)+"."+suf).read_bytes()==b,"decoder "+exe)
    report=dict(geometry=G,qindex=160,frames=2,bytes=len(a),input_sha256=sha(src),ivf_sha256=sha(a),recon_sha256=sha(b),cpu_ledger_exact=True,dual_decoder_exact=True,emulated_driver=True,physical_cuda=False,dispatch={k:v for k,v in d.items() if k!="wall_ms"})
    (out/"report.json").write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
    print(report,flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--native",required=True,type=Path);p.add_argument("--motion",type=Path);p.add_argument("--out",type=Path);p.add_argument("--bin-dir",type=Path)
    a=p.parse_args()
    if a.out:smoke(a.native,a.motion,a.out,a.bin_dir)
    else:LIB=a.native;unittest.main(argv=[sys.argv[0]],verbosity=2)
