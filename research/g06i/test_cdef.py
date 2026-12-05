"""CDEF scalar/native equivalence and actual decoder reference-chain smoke."""
import argparse,ctypes as C,json,random,subprocess,sys,unittest
from pathlib import Path
from encode_cli import NativeCPU,build,execute,need,sha
import cdef,check_wire
import adaptive_partition as ap
import deblock
G=(640,384);PARAMS=(5,12,2,9,2)
def fixture(g):
    w,h=g
    return b"".join(bytes(92+((x//5)*7+(y//7)*11+p*13)%80 for y in range(h//s) for x in range(w//s)) for p,s in enumerate((1,2,2)))
class Units(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.n=NativeCPU.__new__(NativeCPU);cls.n.lib=C.CDLL(str(LIB.resolve()));cls.n.geometry=(192,256)
    def test_direction(self):
        self.assertEqual(cdef.direction([128]*64),(0,0))
        self.assertEqual(cdef.direction([16*y for y in range(8) for x in range(8)])[0],2)
        self.assertEqual(cdef.direction([16*x for y in range(8) for x in range(8)])[0],6)
        self.assertEqual(cdef.direction([8*(x+y) for y in range(8) for x in range(8)])[0],0)
    def test_strength(self):
        self.assertEqual(cdef.adjust(12,0),0)
        self.assertEqual(cdef.adjust(12,1<<18),12)
        self.assertEqual(cdef.constrain(4,4,3),2)
        self.assertEqual(cdef.constrain(-4,4,3),-2)
        self.assertEqual(cdef.constrain(50,4,3),0)
    def test_native_scalar(self):
        g=self.n.geometry;raw=fixture(g);skip=[i%3==0 for i in range(48)]
        for params in (PARAMS,(3,0,4,0,4),(6,15,0,15,0),(4,0,0,9,2),(3,0,0,0,0)):
            actual=self.n.cdef(raw,g,skip,params)
            self.assertEqual(actual,cdef.apply(raw,g,skip,params))
        self.assertNotEqual(self.n.cdef(raw,g,skip,PARAMS),raw)
        self.assertEqual(self.n.cdef(raw,g,[True]*48,PARAMS),raw)
        self.assertIs(self.n.cdef(raw,g,skip,(3,0,0,0,0)),raw)
    def test_skip_and_chroma(self):
        g=self.n.geometry;w,h=g;raw=fixture(g);skip=[True]*48;skip[7]=False
        actual=self.n.cdef(raw,g,skip,(5,0,0,9,2))
        self.assertEqual(actual[:w*h],raw[:w*h]);self.assertNotEqual(actual,raw)
        for p in (1,2):
            pw=w//2;off=w*h+(p-1)*w*h//4
            for y in range(h//2):
                for x in range(pw):
                    if not (16<=y<32 and 16<=x<32):
                        self.assertEqual(actual[off+y*pw+x],raw[off+y*pw+x])
    def test_validation(self):
        g=self.n.geometry;raw=fixture(g);skip=[False]*48
        for p in ((2,1,1,1,1),(3,16,0,0,0),(3,1,3,0,0)):
            with self.assertRaises(ValueError):self.n.cdef(raw,g,skip,p)
        with self.assertRaises(ValueError):self.n.cdef(raw,g,skip[:-1],PARAMS)
        self.n.cdef(raw,g,skip,PARAMS)
        out=C.create_string_buffer(raw,len(raw));fn=self.n.lib.cdef420
        self.assertNotEqual(fn(raw,out,len(raw),*g,bytes([2])+bytes(47),48,*PARAMS),0)
        self.assertEqual(out.raw,raw)
    def test_headers(self):
        import wire,inter_wire
        from check_wire import obu
        seq,_=wire.seq(G,True);check_wire.seq(obu(seq)[0][1],G,True)
        for typ,h in ((0,wire.header(160,cdef=PARAMS)[0]),(1,inter_wire.inter_header(160,tx_select=2,cdef=PARAMS)[0])):
            self.assertEqual(check_wire.hdr(obu(h)[0][1],160,tx_select=2,cdef=PARAMS),typ)

def smoke(out,bin_dir):
    out.mkdir(parents=True,exist_ok=False)
    lib,motion,_=build(out/"build");n=NativeCPU(lib,G,max_frames=8,qindex=160)
    raw=fixture(G);w,h=G
    filters=dict(deblock_level=32,deblock_chroma=24,deblock_sharpness=2)
    _,pre,k=ap.encode_frame(raw,0,n,G)
    post=deblock.apply(pre,G,[b["split"] for b in k["blocks"]],32,24,2)
    ref=cdef.apply(post,G,k["skip_grid"],PARAMS)
    need(ref!=post,"active key CDEF")
    # Motion-free nonzero residual with varying local patterns; third frame
    # is reconstructed from a separately scalar-filtered P1.
    raw1=bytes(max(0,min(255,a+((i%w)//16%3-1)*8)) if i<w*h else a for i,a in enumerate(ref))
    _,pre1,p1=ap.encode_frame(raw1,1,n,G,ref,True,tx_select=2)
    post1=deblock.apply(pre1,G,[b["split"] for b in p1["blocks"]],32,24,2,tx_grid=p1["tx_grid"])
    ref1=cdef.apply(post1,G,p1["skip_grid"],PARAMS)
    src=raw+raw1+ref1
    opts=dict(adaptive=True,adaptive_inter=True,tx_select=2,rd_zero=True,cdef_params=PARAMS,**filters)
    v,y,l,_=execute(src,(0,),n,motion,**opts)
    f=out/"cdef.ivf";f.write_bytes(v)
    rec,fs,_=check_wire.parse(v,"motion",lambda b:n.candidates([b])[0],G,max_frames=8,qindex=160,adaptive=True,adaptive_inter=True,tx_select=2,cdef_params=PARAMS,**filters)
    need(rec==y,"internal reconstruction")
    need(l["frames"][0]["cdef"]["reference_sha256"]==sha(ref)==l["frames"][1]["reference_sha256"],"key CDEF LAST")
    need(l["frames"][1]["cdef"]["reference_sha256"]==sha(ref1)==l["frames"][2]["reference_sha256"],"P1 CDEF LAST")
    for a,b in zip(l["frames"],fs):need(a["skip_grid"]==b["stats"]["skip_grid"],"skip map parity")
    print("CDEF",len(v),[f["cdef"] for f in l["frames"]],flush=True)
    for exe,args,suf in [("aomdec",["--i420","--rawvideo","--threads=1","-o",str(f)+".aom",str(f)],"aom"),("dav1d",["-q","--threads","1","--strict","1","--muxer","yuv","-i",str(f),"-o",str(f)+".dav"],"dav")]:
        p=subprocess.run([str(bin_dir/exe)]+args,capture_output=True,timeout=30)
        need(p.returncode==0,(exe,p.stderr.decode(errors="replace")))
        data=Path(str(f)+"."+suf).read_bytes()
        if data!=y:print("MISMATCH",exe,next((i for i,(a,b) in enumerate(zip(data,y)) if a!=b),None),flush=True)
        need(data==y,"decoder "+exe)
    report=dict(geometry=G,qindex=160,frames=3,params=PARAMS,deblock=filters,bytes=len(v),input_sha256=sha(src),ivf_sha256=sha(v),recon_sha256=sha(y),dual_decoder_exact=True,filtered_last_verified=True,cdef=[a["cdef"] for a in l["frames"]])
    (out/"report.json").write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
    print(report,flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--native",type=Path);p.add_argument("--out",type=Path);p.add_argument("--bin-dir",type=Path)
    a=p.parse_args()
    if a.native:LIB=a.native;unittest.main(argv=[sys.argv[0]],verbosity=2)
    else:smoke(a.out,a.bin_dir)
