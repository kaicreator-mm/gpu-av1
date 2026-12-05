"""Causal unit Wiener RD, deferred entropy, mixed actual AV1 wire."""
import argparse,ctypes as C,json,subprocess,sys,unittest
from pathlib import Path
from encode_cli import NativeCPU,build,execute,need,sha
from stream_cli import stream
import restoration as lr,restoration_wire as rw,adaptive_partition as ap
import check_wire,deblock,cdef
from test_cdef import fixture,G,PARAMS

class Units(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.n=NativeCPU.__new__(NativeCPU);cls.n.lib=C.CDLL(str(LIB.resolve()));cls.n.geometry=(192,256);cls.n.rd_lambda=1
    def test_regions(self):
        g=self.n.geometry;w,h=g
        rects=list(lr.regions(g))
        self.assertEqual(len(rects),12)
        self.assertEqual(rects[0],(0,0,64,56))
        self.assertEqual(rects[-1],(128,184,192,256))
        self.assertEqual(sum((x1-x0)*(y1-y0) for x0,y0,x1,y1 in rects),w*h)
    def test_unit_syntax(self):
        choices=[None,rw.PORTFOLIO[1],None,rw.PORTFOLIO[3],rw.PORTFOLIO[1]]
        refs=rw.initial();rows=[]
        for p in choices:rw.write_unit(lambda f,v,c:rows.append((v,c)),refs,p)
        class E:
            def __init__(self):self.it=iter(rows)
            def read(self,cdf):
                v,c=next(self.it);assert c==cdf;return v
            def bit(self):return self.read(rw.UNIFORM)
        e=E();actual=rw.initial()
        self.assertEqual([rw.read_unit(e,actual,"auto") for _ in choices],choices)
        self.assertEqual(refs,actual);self.assertEqual(list(e.it),[])
    def test_mixed_selection(self):
        g=self.n.geometry;raw=fixture(g);pre=bytes([112])*(g[0]*g[1])+raw[g[0]*g[1]:]
        wanted=[None if i%2 else rw.PORTFOLIO[3] for i in range(12)]
        target=lr.apply_units(raw,g,wanted,pre)
        out,choices,audit=lr.select(self.n,target,raw,g,pre)
        self.assertEqual(choices,wanted);self.assertEqual(out,target)
        for row in audit:self.assertEqual(row["candidates"][row["selected"]]["rd"],min(c["rd"] for c in row["candidates"]))
    def test_switchable_syntax(self):
        choices=[None,rw.PORTFOLIO[1],rw.SWITCH_PORTFOLIO[4],None,rw.PORTFOLIO[3],rw.SWITCH_PORTFOLIO[5],rw.SWITCH_PORTFOLIO[6],rw.PORTFOLIO[1]]
        refs=rw.frame_refs("switchable");rows=[]
        for p in choices:rw.write_switchable(lambda f,v,c:rows.append((v,c)),refs,p)
        class E:
            def __init__(self):self.it=iter(rows)
            def read(self,cdf):
                v,c=next(self.it);assert c==cdf;return v
            def bit(self):return self.read(rw.UNIFORM)
        e=E();actual=rw.frame_refs("switchable")
        self.assertEqual([rw.read_switchable(e,actual) for _ in choices],choices)
        self.assertEqual(refs,actual);self.assertEqual(list(e.it),[])
    def test_switchable_refs(self):
        from copy import deepcopy
        refs=rw.frame_refs("switchable");before=deepcopy(refs)
        add=lambda *a:None
        rw.write_switchable(add,refs,None);self.assertEqual(refs,before)
        rw.write_switchable(add,refs,rw.PORTFOLIO[1]);self.assertEqual(refs[1],before[1])
        saved=deepcopy(refs)
        rw.write_switchable(add,refs,rw.SWITCH_PORTFOLIO[5]);self.assertEqual(refs[0],saved[0])
        self.assertEqual(refs[1],[-24,32])
    def test_switchable_selection(self):
        g=self.n.geometry;raw=fixture(g);pre=bytes([112])*(g[0]*g[1])+raw[g[0]*g[1]:]
        wanted=[(None,rw.PORTFOLIO[3],rw.SWITCH_PORTFOLIO[4])[i%3] for i in range(12)]
        target=lr.apply_units(raw,g,wanted,pre,"switchable")
        out,choices,audit=lr.select(self.n,target,raw,g,pre,"switchable")
        self.assertEqual(choices,wanted);self.assertEqual(out,target)
        for row in audit:self.assertEqual(row["candidates"][row["selected"]]["rd"],min(c["rd"] for c in row["candidates"]))
    def test_switchable_header(self):
        import wire,inter_wire
        for typ,h in ((0,wire.header(160,restoration="switchable")[0]),(1,inter_wire.inter_header(160,tx_select=True,restoration="switchable")[0])):
            self.assertEqual(check_wire.hdr(check_wire.obu(h)[0][1],160,tx_select=True,restoration="switchable"),typ)
    def test_all_none(self):
        g=self.n.geometry;raw=fixture(g)
        out,choices,_=lr.select(self.n,raw,raw,g,raw)
        self.assertEqual(out,raw);self.assertEqual(choices,[None]*12)
    def test_invalid(self):
        g=self.n.geometry;raw=fixture(g)
        with self.assertRaises(ValueError):lr.apply_units(raw,g,[None],raw)
        with self.assertRaises(ValueError):lr.apply_units(raw,g,[(0,0,1,0,0,1)]*12,raw)

def smoke(out,bin_dir,mode="auto",test_lambda=None):
    out.mkdir(parents=True,exist_ok=False)
    lib,motion,_=build(out/"build");n=NativeCPU(lib,G,max_frames=8,qindex=160)
    if test_lambda is not None:n.rd_lambda=test_lambda # controlled fixture only
    w,h=G;raw=bytearray(fixture(G))
    # Alternating broad flat/structured units to exercise actual selection.
    for x0,y0,x1,y1 in lr.regions(G):
        if (x0//64)%2:
            for y in range(y0,y1):raw[y*w+x0:y*w+x1]=bytes([128])*(x1-x0)
    raw=bytes(raw)
    filters=dict(deblock_level=32,deblock_chroma=24,deblock_sharpness=2)
    _,pre,k=ap.encode_frame(raw,0,n,G)
    post=deblock.apply(pre,G,[b["split"] for b in k["blocks"]],32,24,2)
    c=cdef.apply(post,G,k["skip_grid"],PARAMS)
    ref,choices,audit=lr.select(n,raw,c,G,post,mode)
    print("KEY CHOICES", {str(p):choices.count(p) for p in rw.palette(mode)},flush=True)
    if mode=="switchable":
        # A controlled P-frame source made from different restoration
        # candidates of the same reference. Use its actual coded pixels,
        # never inject the wanted decision into the production encoder.
        _,pre1,p1=ap.encode_frame(ref,1,n,G,ref,True,tx_select=True)
        post1=deblock.apply(pre1,G,[b["split"] for b in p1["blocks"]],32,24,2,p1["tx_splits"])
        c1=cdef.apply(post1,G,p1["skip_grid"],PARAMS)
        wanted=[(None,rw.PORTFOLIO[3],rw.SWITCH_PORTFOLIO[4])[i%3] for i in range(60)]
        raw1=lr.apply_units(c1,G,wanted,post1,mode)
    else:raw1=ref
    src=raw+raw1
    opts=dict(adaptive=True,adaptive_inter=True,tx_select=True,rd_zero=True,cdef_params=PARAMS,restoration=mode,**filters)
    v,y,l,_=execute(src,(0,),n,motion,**opts)
    rec,fs,_=check_wire.parse(v,"motion",lambda b:n.candidates([b])[0],G,max_frames=8,qindex=160,adaptive=True,adaptive_inter=True,tx_select=True,cdef_params=PARAMS,restoration=mode,**filters)
    need(rec==y,"internal pixels")
    need(l["frames"][1]["reference_sha256"]==sha(ref),"restored LAST")
    choices=l["frames"][0]["restoration"]["units"]
    all_choices=[p for f in l["frames"] for p in f["restoration"]["units"]]
    need(None in all_choices and any(p is not None for p in all_choices),"mixed actual restoration")
    if mode=="switchable":
        print("ACTUAL TYPES",{str(p):all_choices.count(p) for p in rw.palette(mode)},flush=True)
        if test_lambda is not None:need(any(rw.is_sgr(p) for p in all_choices) and any(p is not None and not rw.is_sgr(p) for p in all_choices),"all three actual restoration types")
    for a,b in zip(l["frames"],fs):
        need(a["restoration"]["units"]==b["stats"]["restoration_units"],"parsed unit choices")
    f=out/"wiener-auto.ivf";f.write_bytes(v)
    for exe,args,suf in [("aomdec",["--i420","--rawvideo","--threads=1","-o",str(f)+".aom",str(f)],"aom"),("dav1d",["-q","--threads","1","--strict","1","--muxer","yuv","-i",str(f),"-o",str(f)+".dav"],"dav")]:
        p=subprocess.run([str(bin_dir/exe)]+args,capture_output=True,timeout=30)
        need(p.returncode==0,(exe,p.stderr.decode(errors="replace")))
        data=Path(str(f)+"."+suf).read_bytes()
        if data!=y:
            i=next((i for i,(a,b) in enumerate(zip(data,y)) if a!=b),None)
            print("MISMATCH",exe,i,flush=True)
        need(data==y,"decoder "+exe)
    if mode=="switchable":
        inp=out/"input.yuv";inp.write_bytes(src)
        stream(inp,out/"stream",G,3,n,motion,**opts)
        need((out/"stream"/"output.ivf").read_bytes()==v,"stream IVF exact")
        need((out/"stream"/"recon.yuv").read_bytes()==y,"stream recon exact")
    report=dict(geometry=G,qindex=160,frames=2,bytes=len(v),input_sha256=sha(src),ivf_sha256=sha(v),recon_sha256=sha(y),dual_decoder_exact=True,filtered_last_verified=True,unit_counts=[{str(p):f["restoration"]["units"].count(p) for p in rw.palette(mode)} for f in l["frames"]],rd=[f["restoration"]["rd"] for f in l["frames"]])
    if mode=="switchable":report.update(stream_exact=True,mode=mode,rd_lambda=n.rd_lambda)
    (out/"report.json").write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
    print("REPORT",{k:v for k,v in report.items() if k!="rd"},flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--native",type=Path);p.add_argument("--out",type=Path);p.add_argument("--bin-dir",type=Path);p.add_argument("--switchable",action="store_true");p.add_argument("--test-lambda",type=float)
    a=p.parse_args()
    if a.native:LIB=a.native;unittest.main(argv=[sys.argv[0]],verbosity=2)
    else:smoke(a.out,a.bin_dir,"switchable" if a.switchable else "auto",a.test_lambda)
