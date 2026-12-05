"""Wiener luma horizontal subset, actual decoder and stream checks."""
import argparse,ctypes as C,json,subprocess,sys,unittest
from pathlib import Path
from encode_cli import NativeCPU,build,execute,need,sha
from stream_cli import stream
import restoration as lr,restoration_wire as rw
import adaptive_partition as ap
import check_wire,deblock,cdef
from test_cdef import fixture,G,PARAMS

YUV=(2,-6,12,3,-7,15,0,-4,12,0,-3,10,0,-2,8,0,-6,15)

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
    def test_full_native(self):
        g=self.n.geometry;w,h=g;raw=fixture(g)
        pre=bytes([100])*(w*h)+raw[w*h:]
        for tap in ((0,0,0,0,0,8),(2,-6,12,3,-7,15),(-5,8,-17,10,-23,46),(0,0,0,0,0,0)):
            actual=self.n.restoration(raw,g,tap,pre)
            self.assertEqual(actual,lr.apply(raw,g,tap,pre))
            self.assertEqual(actual[w*h:],raw[w*h:])
        self.assertEqual(self.n.restoration(raw,g,(0,0,0,0,0,8),pre),self.n.restoration(raw,g,8))
        self.assertEqual(self.n.restoration(raw,g,(0,0,0,0,0,0),pre),raw)
    def test_stripe_context(self):
        g=self.n.geometry;w,h=g
        post=bytes([128])*(w*h*3//2);pre=bytes([64])*(w*h)+post[w*h:]
        tap=(2,-6,12,0,0,0)
        a=self.n.restoration(post,g,tap,pre)
        self.assertEqual(a,lr.apply(post,g,tap,pre))
        self.assertEqual(lr.stripe_context(53,56,120,h),(True,54))
        self.assertEqual(lr.stripe_context(58,0,56,h),(True,57))
        self.assertEqual(lr.stripe_context(-3,0,56,h),(False,0))
        self.assertEqual(lr.stripe_context(h+2,248,256,h),(False,255))
        changed={y for y in range(h) if a[y*w]!=128}
        self.assertTrue(changed)
        self.assertTrue(changed<={y for b in (56,120,184,248) for y in range(b-3,b+3)})
    def test_full_coefficients(self):
        refs=rw.initial();rows=[]
        choices=((2,-6,12,3,-7,15),(-5,8,-17,10,-23,46),(0,0,0,0,0,0),8)
        for t in choices:rw.write_unit(lambda f,v,c:rows.append((v,c)),refs,t)
        class E:
            def __init__(self):self.it=iter(rows)
            def read(self,cdf):
                v,c=next(self.it);assert c==cdf;return v
            def bit(self):return self.read(rw.UNIFORM)
        e=E();actual=rw.initial()
        for t in choices:rw.read_unit(e,actual,t)
        self.assertEqual(actual,refs);self.assertEqual(list(e.it),[])
    def test_sgr_native(self):
        g=self.n.geometry;w,h=g;raw=fixture(g)
        pre=bytes([100])*len(raw)
        for ep in range(10,14):
            for xqd in (-32,32,95):
                tap=("sgr",ep,xqd)
                actual=self.n.restoration(raw,g,tap,pre)
                self.assertEqual(actual,lr.apply(raw,g,tap,pre))
                self.assertEqual(actual[w*h:],raw[w*h:])
        flat=bytes([128])*len(raw)
        self.assertEqual(self.n.restoration(flat,g,("sgr",10,32),flat),flat)
        self.assertNotEqual(self.n.restoration(raw,g,("sgr",10,32),pre),raw)
    def test_sgr_all_sets(self):
        g=self.n.geometry;w,h=g;raw=fixture(g);pre=bytes([100])*len(raw)
        for ep in range(16):
            tap=("sgr",ep,0 if 10<=ep<=13 else -24,95 if ep>=14 else 32)
            actual=self.n.restoration(raw,g,tap,pre)
            self.assertEqual(actual,lr.apply(raw,g,tap,pre),ep)
            self.assertEqual(actual[w*h:],raw[w*h:])
        for ep in range(10,14):
            self.assertEqual(self.n.restoration(raw,g,("sgr",ep,32),pre),self.n.restoration(raw,g,("sgr",ep,0,32),pre))
        self.assertEqual(self.n.restoration(raw,g,("sgr",14,0,95),pre),raw)
    def test_sgr_full_wire(self):
        choices=[("sgr",0,-96,-32),("sgr",14,31,95),("sgr",10,0,95),("sgr",9,-32,32),("sgr",15,-96,95)]
        refs=rw.frame_refs(choices[0]);rows=[]
        self.assertEqual(refs,[-32,31])
        for t in choices:rw.write_frame_unit(lambda f,v,c:rows.append((v,c)),refs,t)
        class E:
            def __init__(self):self.it=iter(rows)
            def read(self,cdf):
                v,c=next(self.it);assert c==cdf;return v
            def bit(self):return self.read(rw.UNIFORM)
        e=E();actual=rw.frame_refs(choices[0])
        for t in choices:rw.read_frame_unit(e,actual,t)
        self.assertEqual(actual,refs);self.assertEqual(list(e.it),[])
    def test_sgr_full_validation(self):
        g=self.n.geometry;raw=fixture(g)
        for t in (("sgr",16,-32,32),("sgr",0,-97,32),("sgr",0,32,32),("sgr",10,1,32),("sgr",14,-32,94)):
            with self.assertRaises(ValueError):self.n.restoration(raw,g,t,raw)
        self.n.restoration(raw,g,("sgr",0,-32,32),raw)
        fn=self.n.lib.sgr420;out=C.create_string_buffer(raw,len(raw))
        self.assertNotEqual(fn(raw,raw,out,len(raw),*g,14,-32,94),0)
        self.assertEqual(out.raw,raw)
    def test_sgr_ab(self):
        self.assertEqual(lr.sgr_ab([128]*9,2589),(1,(255*1152*455+2048)>>12))
        a,b=lr.sgr_ab([0,255,0,255,0,255,0,255,0],2589)
        self.assertEqual((a,b),(256,0))
    def test_sgr_wire(self):
        choices=[("sgr",10,-32),("sgr",13,95),("sgr",11,0),("sgr",10,32)]
        refs=rw.frame_refs(choices[0]);rows=[]
        for t in choices:rw.write_frame_unit(lambda f,v,c:rows.append((v,c)),refs,t)
        class E:
            def __init__(self):self.it=iter(rows)
            def read(self,cdf):
                v,c=next(self.it);assert c==cdf;return v
            def bit(self):return self.read(rw.UNIFORM)
        e=E();actual=rw.frame_refs(choices[0])
        for t in choices:rw.read_frame_unit(e,actual,t)
        self.assertEqual(actual,refs);self.assertEqual(list(e.it),[])
    def test_sgr_header_validation(self):
        import wire,inter_wire
        g=self.n.geometry;raw=fixture(g);tap=("sgr",10,32)
        for bad in (("sgr",9,32),("sgr",14,32),("sgr",10,96),("sgr",10,-33)):
            with self.assertRaises(ValueError):self.n.restoration(raw,g,bad,raw)
        self.n.restoration(raw,g,tap,raw)
        fn=self.n.lib.sgr420_r1;fn.argtypes=[C.c_void_p]*3+[C.c_int]*5;fn.restype=C.c_int;out=C.create_string_buffer(raw,len(raw))
        self.assertNotEqual(fn(raw,raw,out,len(raw),*g,9,32),0);self.assertEqual(out.raw,raw)
        for typ,h in ((0,wire.header(160,cdef=PARAMS,restoration=tap)[0]),(1,inter_wire.inter_header(160,tx_select=2,cdef=PARAMS,restoration=tap)[0])):
            self.assertEqual(check_wire.hdr(check_wire.obu(h)[0][1],160,tx_select=2,cdef=PARAMS,restoration=tap),typ)
    def test_yuv_native(self):
        g=self.n.geometry;w,h=g;raw=fixture(g)
        pre=bytes([100])*(w*h*3//2)
        actual=self.n.restoration(raw,g,YUV,pre)
        self.assertEqual(actual,lr.apply(raw,g,YUV,pre))
        for off,n in ((0,w*h),(w*h,w*h//4),(w*h*5//4,w*h//4)):
            self.assertNotEqual(actual[off:off+n],raw[off:off+n])
        identity=(0,)*18
        self.assertEqual(self.n.restoration(raw,g,identity,pre),raw)
        chroma_only=(0,)*6+YUV[6:]
        self.assertEqual(self.n.restoration(raw,g,chroma_only,pre)[:w*h],raw[:w*h])
    def test_yuv_stripes(self):
        g=self.n.geometry;w,h=g
        post=bytes([128])*(w*h*3//2);pre=bytes([64])*len(post)
        tap=(0,)*6+(0,-4,12,0,0,0)+(0,)*6
        a=self.n.restoration(post,g,tap,pre)
        self.assertEqual(a,lr.apply(post,g,tap,pre))
        self.assertEqual(a[:w*h],post[:w*h])
        self.assertEqual(a[w*h*5//4:],post[w*h*5//4:])
        changed={y for y in range(h//2) if a[w*h+y*(w//2)]!=128}
        self.assertTrue(changed)
        self.assertTrue(changed<={y for b in (28,60,92,124) for y in range(b-2,b+2)})
    def test_yuv_unit_wire(self):
        refs=rw.frame_refs(YUV);rows=[]
        alt=YUV[:6]+YUV[12:]+YUV[6:12]
        for t in (YUV,alt,YUV):rw.write_frame_unit(lambda f,v,c:rows.append((v,c)),refs,t)
        class E:
            def __init__(self):self.it=iter(rows)
            def read(self,cdf):
                v,c=next(self.it);assert c==cdf;return v
            def bit(self):return self.read(rw.UNIFORM)
        e=E();actual=rw.frame_refs(YUV)
        for t in (YUV,alt,YUV):rw.read_frame_unit(e,actual,t)
        self.assertEqual(actual,refs);self.assertEqual(list(e.it),[])
    def test_yuv_validation_header(self):
        import wire,inter_wire
        g=self.n.geometry;raw=fixture(g)
        invalid=YUV[:6]+(1,)+YUV[7:]
        with self.assertRaises(ValueError):self.n.restoration(raw,g,invalid,raw)
        self.n.restoration(raw,g,YUV,raw)
        fn=self.n.lib.wiener420_yuv;out=C.create_string_buffer(raw,len(raw))
        self.assertNotEqual(fn(raw,raw,out,len(raw),*g,(C.c_int*18)(*invalid)),0)
        self.assertEqual(out.raw,raw)
        for typ,h in ((0,wire.header(160,cdef=PARAMS,restoration=YUV)[0]),(1,inter_wire.inter_header(160,tx_select=2,cdef=PARAMS,restoration=YUV)[0])):
            self.assertEqual(check_wire.hdr(check_wire.obu(h)[0][1],160,tx_select=2,cdef=PARAMS,restoration=YUV),typ)
    def test_full_validation(self):
        g=self.n.geometry;raw=fixture(g)
        for t in ((1,2,3),(-6,0,0,0,0,0),(0,0,0,0,0,47),(0,0,0,0,False,0)):
            with self.assertRaises(ValueError):self.n.restoration(raw,g,t,raw)
        with self.assertRaises(ValueError):self.n.restoration(raw,g,(0,0,0,0,0,0))
        self.n.restoration(raw,g,(0,0,0,0,0,0),raw)
        fn=self.n.lib.wiener420_2d;out=C.create_string_buffer(raw,len(raw))
        self.assertNotEqual(fn(raw,raw,out,len(raw),*g,(C.c_int*6)(0,0,0,0,0,47)),0)
        self.assertEqual(out.raw,raw)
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

def smoke(out,bin_dir,full=False,yuv=False,sgr=False,sgr_full=None):
    out.mkdir(parents=True,exist_ok=False)
    lib,motion,_=build(out/"build");n=NativeCPU(lib,G,max_frames=8,qindex=160)
    raw=fixture(G);tap=("sgr",*sgr_full) if sgr_full is not None else ("sgr",10,32) if sgr else YUV if yuv else (2,-6,12,3,-7,15) if full else 8
    filters=dict(deblock_level=32,deblock_chroma=24,deblock_sharpness=2)
    _,pre,k=ap.encode_frame(raw,0,n,G)
    post=deblock.apply(pre,G,[b["split"] for b in k["blocks"]],32,24,2)
    c=cdef.apply(post,G,k["skip_grid"],PARAMS)
    ref=lr.apply(c,G,tap,post);need(ref!=c,"active restoration")
    if yuv:
        w,h=G
        for off,npx in ((0,w*h),(w*h,w*h//4),(w*h*5//4,w*h//4)):
            need(ref[off:off+npx]!=c[off:off+npx],"active all planes")
    # P1 is prediction-only before its own filters. P2 source generated
    # independently from the filtered P1 reconstruction.
    _,pre1,p1=ap.encode_frame(ref,1,n,G,ref,True,tx_select=True)
    post1=deblock.apply(pre1,G,[b["split"] for b in p1["blocks"]],32,24,2,p1["tx_splits"])
    ref1=lr.apply(cdef.apply(post1,G,p1["skip_grid"],PARAMS),G,tap,post1)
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
    if full or yuv or sgr or sgr_full is not None:
        inp=out/"input.yuv";inp.write_bytes(src)
        stream(inp,out/"stream",G,3,n,motion,**opts)
        need((out/"stream"/"output.ivf").read_bytes()==v,"stream IVF exact")
        need((out/"stream"/"recon.yuv").read_bytes()==y,"stream recon exact")
    report=dict(geometry=G,qindex=160,frames=3,tap=tap,bytes=len(v),input_sha256=sha(src),ivf_sha256=sha(v),recon_sha256=sha(y),dual_decoder_exact=True,filtered_last_verified=True,restoration=[a["restoration"] for a in l["frames"]])
    if yuv:report.update(active_planes=3,chroma_unit_size=32)
    if full or yuv or sgr or sgr_full is not None:report.update(stream_exact=True,pre_cdef_context_differs=post!=c)
    (out/"report.json").write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
    print(report,flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--native",type=Path);p.add_argument("--out",type=Path);p.add_argument("--bin-dir",type=Path);p.add_argument("--full",action="store_true");p.add_argument("--yuv",action="store_true");p.add_argument("--sgr",action="store_true");p.add_argument("--sgr-full",nargs=3,type=int)
    a=p.parse_args()
    if a.native:LIB=a.native;unittest.main(argv=[sys.argv[0]],verbosity=2)
    else:smoke(a.out,a.bin_dir,a.full,a.yuv,a.sgr,a.sgr_full)
