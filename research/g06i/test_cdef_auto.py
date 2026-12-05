"""Bounded CDEF auto selection and wire/stream delivery."""
import argparse,ctypes as C,json,subprocess,sys,unittest
from pathlib import Path
from encode_cli import NativeCPU,build,execute,need,sha
from stream_cli import stream
import adaptive_partition as ap
import cdef,check_wire,deblock
from test_cdef import fixture,G,PARAMS

class Units(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.n=NativeCPU.__new__(NativeCPU);cls.n.lib=C.CDLL(str(LIB.resolve()));cls.n.geometry=(192,256)
    def test_minimum_actual_sse(self):
        g=self.n.geometry;raw=fixture(g);skip=[False]*48
        target=cdef.apply(raw,g,skip,PARAMS)
        selected,out,rows=cdef.select(self.n,target,raw,g,skip)
        self.assertEqual(out,target);self.assertNotEqual(selected,cdef.PORTFOLIO[0])
        self.assertEqual(len(rows),len(cdef.PORTFOLIO))
        for row in rows:
            ref=cdef.apply(raw,g,skip,row["params"])
            self.assertEqual(row["sse"],sum((a-b)**2 for a,b in zip(target,ref)))
        self.assertEqual(min(r["sse"] for r in rows),0)
    def test_noop(self):
        g=self.n.geometry;raw=fixture(g)
        for target,skip in ((raw,[False]*48),(bytes(len(raw)),[True]*48)):
            selected,out,rows=cdef.select(self.n,target,raw,g,skip)
            self.assertEqual(selected,cdef.PORTFOLIO[0]);self.assertIs(out,raw);self.assertEqual(len(rows),1)
    def test_header(self):
        import wire,inter_wire
        for p in cdef.PORTFOLIO:
            for typ,h in ((0,wire.header(160,cdef=p)[0]),(1,inter_wire.inter_header(160,tx_select=True,cdef=p)[0])):
                self.assertEqual(check_wire.hdr(check_wire.obu(h)[0][1],160,tx_select=True,cdef="auto",return_cdef=True),(typ,p))
        bad=wire.header(160,cdef=(3,1,0,0,0))[0]
        with self.assertRaises(Exception):check_wire.hdr(check_wire.obu(bad)[0][1],160,cdef="auto")
    def test_source_validation(self):
        g=self.n.geometry
        with self.assertRaises(ValueError):cdef.select(self.n,b"",fixture(g),g,[False]*48)

def smoke(out,bin_dir):
    out.mkdir(parents=True,exist_ok=False)
    lib,motion,_=build(out/"build");n=NativeCPU(lib,G,max_frames=8,qindex=160)
    w,h=G;raw=fixture(G)
    filters=dict(deblock_level=32,deblock_chroma=24,deblock_sharpness=2)
    _,pre,k=ap.encode_frame(raw,0,n,G)
    post=deblock.apply(pre,G,[b["split"] for b in k["blocks"]],32,24,2)
    selected,ref,rows=cdef.select(n,raw,post,G,k["skip_grid"])
    print("KEY",selected,rows,flush=True)
    raw1=bytes(max(0,min(255,a+((i%w)//16%3-1)*8)) if i<w*h else a for i,a in enumerate(ref))
    _,pre1,p1=ap.encode_frame(raw1,1,n,G,ref,True,tx_select=True)
    post1=deblock.apply(pre1,G,[b["split"] for b in p1["blocks"]],32,24,2,p1["tx_splits"])
    _,ref1,_=cdef.select(n,raw1,post1,G,p1["skip_grid"])
    src=raw+raw1+ref1
    opts=dict(adaptive=True,adaptive_inter=True,tx_select=True,rd_zero=True,cdef_params="auto",**filters)
    v,y,l,_=execute(src,(0,),n,motion,**opts)
    rec,fs,_=check_wire.parse(v,"motion",lambda b:n.candidates([b])[0],G,max_frames=8,qindex=160,adaptive=True,adaptive_inter=True,tx_select=True,cdef_params="auto",**filters)
    need(rec==y,"internal pixels")
    selections=[f["cdef"]["params"] for f in l["frames"]]
    print("SELECTED",selections,flush=True)
    need(any(any(p[1:]) for p in selections) and selections[-1]==cdef.PORTFOLIO[0],"nonzero and no-op selections")
    for f,parsed in zip(l["frames"],fs):
        need(f["cdef"]["params"]==parsed["stats"]["cdef_params"],"header strength parity")
        rows=f["cdef"]["candidates"];need(min(r["sse"] for r in rows)==next(r["sse"] for r in rows if r["params"]==f["cdef"]["params"]),"minimum SSE")
    for i in (1,2):need(l["frames"][i]["reference_sha256"]==l["frames"][i-1]["cdef"]["reference_sha256"],"filtered LAST")
    f=out/"cdef-auto.ivf";f.write_bytes(v)
    for exe,args,suf in [("aomdec",["--i420","--rawvideo","--threads=1","-o",str(f)+".aom",str(f)],"aom"),("dav1d",["-q","--threads","1","--strict","1","--muxer","yuv","-i",str(f),"-o",str(f)+".dav"],"dav")]:
        p=subprocess.run([str(bin_dir/exe)]+args,capture_output=True,timeout=30)
        need(p.returncode==0,(exe,p.stderr.decode(errors="replace")))
        need(Path(str(f)+"."+suf).read_bytes()==y,"decoder "+exe)
    # Real file-stream API, one closed GOP: byte-identical to bounded encode.
    inp=out/"input.yuv";inp.write_bytes(src)
    st=stream(inp,out/"stream",G,3,n,motion,**opts)
    need((out/"stream"/"output.ivf").read_bytes()==v,"stream IVF exact")
    need((out/"stream"/"recon.yuv").read_bytes()==y,"stream pixels exact")
    report=dict(geometry=G,qindex=160,frames=3,bytes=len(v),selected=selections,
        candidates=[f["cdef"]["candidates"] for f in l["frames"]],input_sha256=sha(src),ivf_sha256=sha(v),recon_sha256=sha(y),
        dual_decoder_exact=True,filtered_last_verified=True,stream_exact=True)
    (out/"report.json").write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
    print(report,flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--native",type=Path);p.add_argument("--out",type=Path);p.add_argument("--bin-dir",type=Path)
    a=p.parse_args()
    if a.native:LIB=a.native;unittest.main(argv=[sys.argv[0]],verbosity=2)
    else:smoke(a.out,a.bin_dir)
