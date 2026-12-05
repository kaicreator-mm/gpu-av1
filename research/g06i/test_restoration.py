"""Wiener luma horizontal subset, actual decoder and stream checks."""
import argparse,ctypes as C,json,subprocess,sys,unittest
from pathlib import Path
from encode_cli import NativeCPU,build,execute,need,sha
from stream_cli import stream
import restoration as lr,restoration_wire as rw
import adaptive_partition as ap
import check_wire,deblock,cdef
from test_cdef import fixture,G,PARAMS

class Reader:
    def __init__(self,bits):self.bits=iter(bits)
    def bit(self):return next(self.bits)

class Units(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.n=NativeCPU.__new__(NativeCPU);cls.n.lib=C.CDLL(str(LIB.resolve()));cls.n.geometry=(192,256)
    def test_subexp(self):
        for low,hi,k in zip(rw.MIN,rw.MAX,rw.K):
            for r in range(low,hi+1):
                for v in range(low,hi+1):
                    e=Reader(rw.signed_bits(low,hi+1,k,r,v))
                    self.assertEqual(rw.read_signed(e,low,hi+1,k,r),v)
                    self.assertEqual(list(e.bits),[])
    def test_reference_sequence(self):
        refs=rw.initial();rows=[]
        for tap in (8,8,16,46,1):
            rw.write_unit(lambda f,v,c:rows.append((v,c)),refs,tap)
        class E:
            def __init__(self):self.it=iter(rows)
            def read(self,cdf):
                v,c=next(self.it);assert c==cdf;return v
            def bit(self):return self.read(rw.UNIFORM)
        e=E();actual=rw.initial()
        for tap in (8,8,16,46,1):rw.read_unit(e,actual,tap)
        self.assertEqual(actual,refs);self.assertEqual(list(e.it),[])
    def test_native(self):
        g=self.n.geometry;w,h=g;raw=fixture(g)
        for tap in (1,8,46):
            actual=self.n.restoration(raw,g,tap)
            self.assertEqual(actual,lr.apply(raw,g,tap))
            self.assertEqual(actual[w*h:],raw[w*h:])
        self.assertNotEqual(self.n.restoration(raw,g,8),raw)
        flat=bytes([128])*len(raw)
        self.assertEqual(self.n.restoration(flat,g,46),flat)
    def test_validation(self):
        g=self.n.geometry;raw=fixture(g)
        for tap in (0,47,-1,True,None):
            with self.assertRaises(ValueError):self.n.restoration(raw,g,tap)
        self.n.restoration(raw,g,8)
        out=C.create_string_buffer(raw,len(raw));fn=self.n.lib.wiener420_h
        self.assertNotEqual(fn(raw,out,len(raw),*g,47),0);self.assertEqual(out.raw,raw)
    def test_header(self):
        import wire,inter_wire
        for c in (None,PARAMS):
            seq,_=wire.seq(G,c is not None,True)
            check_wire.seq(check_wire.obu(seq)[0][1],G,c is not None,True)
            for typ,h in ((0,wire.header(160,cdef=c,restoration=8)[0]),(1,inter_wire.inter_header(160,tx_select=2,cdef=c,restoration=8)[0])):
                self.assertEqual(check_wire.hdr(check_wire.obu(h)[0][1],160,tx_select=2,cdef=c,restoration=8),typ)

def smoke(out,bin_dir):
    out.mkdir(parents=True,exist_ok=False)
    lib,motion,_=build(out/"build");n=NativeCPU(lib,G,max_frames=8,qindex=160)
    raw=fixture(G);tap=8
    filters=dict(deblock_level=32,deblock_chroma=24,deblock_sharpness=2)
    _,pre,k=ap.encode_frame(raw,0,n,G)
    post=deblock.apply(pre,G,[b["split"] for b in k["blocks"]],32,24,2)
    c=cdef.apply(post,G,k["skip_grid"],PARAMS)
    ref=lr.apply(c,G,tap);need(ref!=c,"active restoration")
    # P1 is prediction-only before its own filters. P2 source generated
    # independently from the filtered P1 reconstruction.
    _,pre1,p1=ap.encode_frame(ref,1,n,G,ref,True,tx_select=True)
    post1=deblock.apply(pre1,G,[b["split"] for b in p1["blocks"]],32,24,2,p1["tx_splits"])
    ref1=lr.apply(cdef.apply(post1,G,p1["skip_grid"],PARAMS),G,tap)
    src=raw+ref+ref1
    opts=dict(adaptive=True,adaptive_inter=True,tx_select=True,rd_zero=True,cdef_params=PARAMS,restoration=tap,**filters)
    v,y,l,_=execute(src,(0,),n,motion,**opts)
    f=out/"wiener.ivf";f.write_bytes(v)
    rec,fs,_=check_wire.parse(v,"motion",lambda b:n.candidates([b])[0],G,max_frames=8,qindex=160,adaptive=True,adaptive_inter=True,tx_select=True,cdef_params=PARAMS,restoration=tap,**filters)
    need(rec==y,"internal pixels")
    need(l["frames"][0]["restoration"]["reference_sha256"]==sha(ref)==l["frames"][1]["reference_sha256"],"restored key LAST")
    need(l["frames"][1]["restoration"]["reference_sha256"]==sha(ref1)==l["frames"][2]["reference_sha256"],"restored P1 LAST")
    print("WIENER",len(v),[f["restoration"] for f in l["frames"]],flush=True)
    for exe,args,suf in [("aomdec",["--i420","--rawvideo","--threads=1","-o",str(f)+".aom",str(f)],"aom"),("dav1d",["-q","--threads","1","--strict","1","--muxer","yuv","-i",str(f),"-o",str(f)+".dav"],"dav")]:
        p=subprocess.run([str(bin_dir/exe)]+args,capture_output=True,timeout=30)
        need(p.returncode==0,(exe,p.stderr.decode(errors="replace")))
        data=Path(str(f)+"."+suf).read_bytes()
        if data!=y:
            i=next((i for i,(a,b) in enumerate(zip(data,y)) if a!=b),None)
            print("MISMATCH",exe,i, "actual",data[i] if i is not None else None,"expected",y[i] if i is not None else None,flush=True)
        need(data==y,"decoder "+exe)
    report=dict(geometry=G,qindex=160,frames=3,tap=tap,bytes=len(v),input_sha256=sha(src),ivf_sha256=sha(v),recon_sha256=sha(y),dual_decoder_exact=True,filtered_last_verified=True,restoration=[a["restoration"] for a in l["frames"]])
    (out/"report.json").write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
    print(report,flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--native",type=Path);p.add_argument("--out",type=Path);p.add_argument("--bin-dir",type=Path)
    a=p.parse_args()
    if a.native:LIB=a.native;unittest.main(argv=[sys.argv[0]],verbosity=2)
    else:smoke(a.out,a.bin_dir)
