"""Exact symbol metadata/rate and prepared driver transaction tests."""
import argparse,ctypes as C,random,math,sys,unittest
from pathlib import Path
from encode_cli import NativeCPU
import adaptive_partition as ap,ac_wire as ac
from driver import Device,D,V,U
from test_adaptive_gpu import Emulator,descriptor
import adaptive_gpu as gpu
from unittest.mock import patch

class SerialEmulator(Emulator):
    prepare_serial_pair=Device.prepare_serial_pair
    def __init__(self,cubin):
        super().__init__(cubin);self.closed=False;self.node_executions=0
        self.buffers=[]
        self.trace=[];self.attr_queries=0
    def reserve(self,sizes):
        out=[]
        for n in sizes:
            p=D(self.next);self.next+=1;self.buffers.append((p,n));self.bytes+=n;out.append(p)
        return out
    def scratch_bound(self,*args):
        self.attr_queries+=1;return super().scratch_bound(*args)
    def upload(self,p,b):
        assert len(b)<=next(n for q,n in self.buffers if q is p)
        self.content[p.value]=b;self.trace.append("upload")
    def memset(self,p,value,n):
        assert n<=next(k for q,k in self.buffers if q is p)
        self.content[p.value]=bytes([value])*n;self.trace.append("memset")
    def launch(self,f,g,gy,gz,b,by,bz,sm,stream,params,extra):
        assert (gy,gz,by,bz,sm,stream,extra)==(1,1,1,1,0,None,None)
        args=[C.cast(params[i],C.POINTER(t)).contents for i,t in enumerate((D,D,U))]
        self.trace.append("launch")
        # Emulator.invoke increments launch counters, whereas Device
        # prepared closure owns the counter in this path.
        self.invoke(f,g,b,args,stream);self.launches-=1
    def download(self,p,n):
        self.trace.append("download");return super().download(p,n)
    def close(self):
        self.closed=True;return super().close()
class Units(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.n=NativeCPU(LIB,(640,384),qindex=160)
    def test_symbols_reference(self):
        # Compare old source loaded from the caller's pinned revision.
        import importlib.util
        spec=importlib.util.spec_from_file_location("old_ac_wire",OLD)
        old=importlib.util.module_from_spec(spec);spec.loader.exec_module(old)
        rng=random.Random(132)
        for n,p,inter in ((64,0,False),(32,0,False),(32,0,True),(32,1,False),(16,1,False)):
            for case in range(80):
                v=[0]*min(n,32)**2
                for i in ac.scan_for(n)[:case%17]:v[i]=rng.randrange(-63,64)
                if case%3==0:v[0]=rng.randrange(-1023,1024)
                prof=ap.profile(n,p,[(case%3,case%3)],[(0,0)],inter)
                rows,ctx=ap.tx_rows(v,p,2,3,0,prof)
                a=[[0]*3 for _ in range(3)];l=[0]*3;ad=[[0]*3 for _ in range(3)];ld=[0]*3;expected=[]
                r=old.encode_txb(v,p,2,3,0,a,l,ad,ld,expected,profile=prof)
                self.assertEqual(rows,expected)
                self.assertEqual(ctx,(r["cul_level"],r["dc_category"]))
                self.assertEqual(ap.rate(rows),sum(-math.log2((c[x["symbol"]]-(c[x["symbol"]-1] if x["symbol"] else 0))/32768) for x,c in rows))
    def test_symbol_guard(self):
        for v,cdf in ((-1,(16384,32768)),(2,(16384,32768)),(0,(16384,32767)),(0,())):
            rows=[]
            with self.assertRaises(RuntimeError):ac.append_symbol(rows,"x",v,cdf,0,0,0)
            self.assertEqual(rows,[])
        for cdf in ((32768,32768),(40000,32768)):
            with self.assertRaises(RuntimeError):ap.rate([({"symbol":1},cdf)])
    def test_serial_pair(self):
        SerialEmulator.native=self.n;SerialEmulator.broken=None
        with patch.object(gpu,"Device",SerialEmulator),patch.dict("os.environ",{"GPU_AV1_EXPERIMENTAL_SERIAL":"1"}):
            d=gpu.AdaptiveGPU(b"fake",self.n);queries=d.d.attr_queries
            for n,count in ((16,1),(64,2),(32,1),(16,2)):
                a=descriptor(n,160,0);src=a["prediction"];vs=[a["coeff"]]*count
                got=d.score_candidates(n,src,src,vs,0)
                expected=self.n.candidates([a])[0]
                for o in got:
                    self.assertEqual(o["recon"],expected["recon"])
                    self.assertEqual(o["sse"],self.n.sse(n,src,expected["recon"]))
            self.assertEqual(d.d.attr_queries,queries)
            self.assertEqual(d.d.trace,["upload","memset","launch","download"]*4)
            self.assertEqual(d.close()["serial_batches"],4)
    def test_serial_bounds_and_failure(self):
        SerialEmulator.native=self.n;SerialEmulator.broken=None
        with patch.object(gpu,"Device",SerialEmulator),patch.dict("os.environ",{"GPU_AV1_EXPERIMENTAL_SERIAL":"1"}):
            d=gpu.AdaptiveGPU(b"fake",self.n)
            with self.assertRaises(ValueError):d.serial[1](b"x",10**7)
            self.assertEqual(d.d.launches,0)
            a=descriptor(16,160,0)
            d.d.broken="short"
            with self.assertRaises(RuntimeError):d.score_candidates(16,a["prediction"],a["prediction"],[a["coeff"]],0)
            self.assertTrue(d.failed)
            with self.assertRaises(RuntimeError):d.close()
            self.assertTrue(d.d.context_destroyed)
            with self.assertRaises(RuntimeError):d.serial[1](b"x",1)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--native",type=Path,required=True);p.add_argument("--old-ac",type=Path,required=True)
    a=p.parse_args();LIB=a.native;OLD=a.old_ac;unittest.main(argv=[sys.argv[0]],verbosity=2)
