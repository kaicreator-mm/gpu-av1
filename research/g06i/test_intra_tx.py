"""Independent intra TX32 depth with reconstructed intra prediction."""
import argparse,json,subprocess,sys,unittest
from pathlib import Path
from encode_cli import NativeCPU,build,execute,need,sha
import adaptive_partition as ap,intra_tx as itx,check_wire,deblock
G=(640,384)
def fixture(g):
    w,h=g
    return bytes(128+(18,-20,26,-24)[(y//32%2)*2+x//32%2] if (x//64+y//64)%3 else 128 for y in range(h) for x in range(w))+bytes([128])*(w*h//2)
class Units(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.n=NativeCPU(LIB,(192,256),qindex=160)
    def test_depth_context(self):
        t=ap.Trial([],{},G,0,0,0)
        self.assertEqual(itx.depth_cdf(t,2,2,64)[1],0)
        t.cells[(2,1)]=(64,0,[(0,0)]*3,(0,0),32)
        t.cells[(1,2)]=(64,0,[(0,0)]*3,(0,0),64)
        self.assertEqual(itx.depth_cdf(t,2,2,64)[1],1)
        self.assertEqual(itx.depth_cdf(t,2,2,32)[1],2)
    def test_prediction(self):
        t=ap.Trial([bytearray(192*256),bytearray(192*256//4),bytearray(192*256//4)],{},(192,256),0,0,0)
        a=dict(recon=[80]*1024);b=dict(recon=[160]*1024);c=dict(recon=[100]*1024)
        self.assertEqual(itx.predict(t,0,0,0,0,[]),128)
        self.assertEqual(itx.predict(t,0,0,1,0,[a]),80)
        self.assertEqual(itx.predict(t,0,0,0,1,[a,b]),80)
        self.assertEqual(itx.predict(t,0,0,1,1,[a,b,c]),130)
    def test_reconstruction(self):
        g=(192,256);raw=fixture(g)
        tile,rec,l=ap.encode_frame(raw,0,self.n,g,intra_tx=True)
        got,_,stats=ap.parse_key(check_wire.obu(tile)[0][1],0,lambda d:self.n.candidates([d])[0],g,160,intra_tx=True)
        self.assertEqual(got,rec);self.assertEqual(stats["tx_splits"],l["tx_splits"])
        self.assertTrue(any(l["tx_splits"]))
    def test_guard(self):
        with self.assertRaises(RuntimeError):execute(None,None,None,None,intra_tx=True)
        with self.assertRaises(Exception):itx.depth_rows(ap.Trial([],{},G,0,0,0),0,0,32,True)
def smoke(out,bin_dir,combined=False):
    out.mkdir(parents=True,exist_ok=False);lib,motion,_=build(out/"build")
    n=NativeCPU(lib,G,max_frames=8,qindex=160)
    raw=fixture(G)
    _,pre,k=ap.encode_frame(raw,0,n,G,intra_tx=True)
    filters=dict(deblock_level=32,deblock_chroma=24,deblock_sharpness=2)
    ref=deblock.apply(pre,G,[b["split"] for b in k["blocks"]],32,24,2,k["tx_splits"])
    extra={}
    if combined:
        import cdef,restoration
        from test_cdef import PARAMS
        pre_cdef=ref
        ref=cdef.apply(ref,G,k["skip_grid"],PARAMS)
        _,choices,_=restoration.select(n,raw,ref,G,pre_cdef,"switchable")
        ref=restoration.apply_units(ref,G,choices,pre_cdef,"switchable")
        extra=dict(tx_select=2,cdef_params=PARAMS,restoration="switchable")
    src=raw+ref
    opts=dict(adaptive=True,adaptive_inter=True,intra_tx=True,rd_zero=True,**filters,**extra)
    v,y,l,_=execute(src,(0,),n,motion,**opts)
    rec,fs,_=check_wire.parse(v,"motion",lambda b:n.candidates([b])[0],G,max_frames=8,qindex=160,**{k:v for k,v in opts.items() if k!="rd_zero"})
    need(rec==y,"parser pixels");need(k["tx_splits"]==l["frames"][0]["tx_splits"]==fs[0]["stats"]["tx_splits"],"TX maps")
    count=sum(k["tx_splits"]);need(count>0,"actual independent TX32")
    need(l["frames"][1]["reference_sha256"]==sha(ref),"filtered LAST")
    f=out/"intra-tx.ivf";f.write_bytes(v)
    print("TX32",count,"BYTES",len(v),flush=True)
    for exe,args,suf in [("aomdec",["--i420","--rawvideo","--threads=1","-o",str(f)+".aom",str(f)],"aom"),("dav1d",["-q","--threads","1","--strict","1","--muxer","yuv","-i",str(f),"-o",str(f)+".dav"],"dav")]:
        p=subprocess.run([str(bin_dir/exe)]+args,capture_output=True,timeout=30)
        need(p.returncode==0,(exe,p.stderr.decode(errors="replace")))
        data=Path(str(f)+"."+suf).read_bytes()
        if data!=y:print("MISMATCH",exe,next((i for i,(a,b) in enumerate(zip(data,y)) if a!=b),None),flush=True)
        need(data==y,"decoder "+exe)
    if combined:
        from stream_cli import stream
        inp=out/"input.yuv";inp.write_bytes(src)
        stream(inp,out/"stream",G,3,n,motion,**opts)
        need((out/"stream"/"output.ivf").read_bytes()==v,"stream IVF exact")
        need((out/"stream"/"recon.yuv").read_bytes()==y,"stream recon exact")
        need(l["frames"][0]["restoration"]["units"]==fs[0]["stats"]["restoration_units"],"restoration choices")
    report=dict(geometry=G,qindex=160,frames=2,independent_split=count,bytes=len(v),input_sha256=sha(src),ivf_sha256=sha(v),recon_sha256=sha(y),dual_decoder_exact=True,filtered_last_verified=True)
    if combined:report.update(stream_exact=True,combined=extra)
    (out/"report.json").write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
    print(report,flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--native",type=Path);p.add_argument("--out",type=Path);p.add_argument("--bin-dir",type=Path);p.add_argument("--combined",action="store_true")
    a=p.parse_args()
    if a.native:LIB=a.native;unittest.main(argv=[sys.argv[0]],verbosity=2)
    else:smoke(a.out,a.bin_dir,a.combined)
