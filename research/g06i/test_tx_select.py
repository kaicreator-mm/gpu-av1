"""Independent luma transform selection in aligned inter frames."""
import argparse,json,subprocess,sys,unittest
from pathlib import Path
from encode_cli import NativeCPU,build,execute,need,sha
import adaptive_partition as ap
import check_wire
G=(640,384)

def fixture(ref):
    w,h=G;out=bytearray(ref)
    # Each quadrant has its own constant residual; chroma stays unchanged.
    for y in range(h):
        for x in range(w):
            if (x//64+y//64)%3:
                d=(18,-20,26,-24)[(y//32%2)*2+x//32%2]
                out[y*w+x]=max(0,min(255,ref[y*w+x]+d))
    return bytes(out)

class Units(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.n=NativeCPU(LIB,G,qindex=160)
    def test_contexts(self):
        t=ap.Trial([],{},G,0,0,1)
        self.assertEqual([r["context"] for r,_ in ap.tx_split_rows(t,0,0,64,True)],[0,3,3,3,3])
        t.cells[(0,1)]=(64,0,[(0,0)]*3,(0,0),32)
        self.assertEqual(ap.tx_split_rows(t,0,2,64,False)[0][0]["context"],1)
        t.cells[(0,1)]=(64,1,[(0,0)]*3,(0,0),32)
        self.assertEqual(ap.tx_split_rows(t,0,2,64,False)[0][0]["context"],0)
        self.assertEqual(ap.tx_split_rows(t,0,0,32,False)[0][0]["context"],6)
    def test_skip_contexts(self):
        for a,l,v in ((0,0,1),(1,0,2),(4,0,3),(1,2,4),(1,8,5),(5,8,6)):
            self.assertEqual(ap.sub_profile([(a,0)],[(l,0)])["skip_ctx"],v)
    def test_reconstruction(self):
        ref=bytes([128])*(G[0]*G[1]*3//2);src=fixture(ref)
        tile,rec,ledger=ap.encode_frame(src,1,self.n,G,ref,True,tx_select=True)
        from check_wire import obu
        got,_,stats=ap.parse_key(obu(tile)[0][1],1,lambda d:self.n.candidates([d])[0],G,160,ref,tx_select=True)
        self.assertEqual(got,rec)
        leaves=[b for sb in ledger["blocks"] for b in sb["leaves"]]
        self.assertTrue(any(b["size"]==64 and "transforms" in b["planes"][0] for b in leaves))
    def test_guard(self):
        with self.assertRaises(RuntimeError):execute(None,None,None,None,tx_select=True)
        with self.assertRaises(RuntimeError):execute(None,None,None,None,adaptive_inter=True,tx_select=True,visible_geometry=(1920,1080))

def smoke(out,bin_dir,filtered=False):
    out.mkdir(parents=True,exist_ok=False)
    lib,motion,_=build(out/"build")
    n=NativeCPU(lib,G,max_frames=8,qindex=160);w,h=G
    raw=bytes([128])*(w*h*3//2)
    src=raw+fixture(raw)
    filters=dict(deblock_level=32,deblock_chroma=24,deblock_sharpness=2) if filtered else {}
    if filtered:
        # Build third frame from an independently scalar-filtered P1.
        import deblock
        _,pre,l1=ap.encode_frame(fixture(raw),1,n,G,raw,True,tx_select=True)
        splits=[b["split"] for b in l1["blocks"]]
        ref=deblock.apply(pre,G,splits,32,24,2,l1["tx_splits"])
        need(ref!=pre,"TX-only filter changes pixels")
        src+=ref
    opts=dict(adaptive=True,adaptive_inter=True,tx_select=True,rd_zero=True,**filters)
    v,y,l,_=execute(src,(0,),n,motion,**opts)
    f=out/"tx-select.ivf";f.write_bytes(v)
    rec,fs,_=check_wire.parse(v,"motion",lambda b:n.candidates([b])[0],G,max_frames=8,qindex=160,adaptive=True,adaptive_inter=True,tx_select=True,**filters)
    need(rec==y,"developer reconstruction")
    leaves=[b for sb in l["frames"][1]["blocks"] for b in sb["leaves"]]
    count=sum(b["size"]==64 and "transforms" in b["planes"][0] for b in leaves)
    need(count>0,"independent TX32 selection")
    need(l["frames"][1]["tx_splits"]==fs[1]["stats"]["tx_splits"],"TX map syntax parity")
    if filtered:
        p1=l["frames"][1]
        need(p1["deblock"]["pre_filter_sha256"]!=p1["deblock"]["post_filter_sha256"],"active TX deblock")
        need(p1["deblock"]["reference_sha256"]==sha(ref)==l["frames"][2]["reference_sha256"],"filtered LAST chain")
        need(l["frames"][2]["deblock"]["pre_filter_sha256"]==sha(ref),"P2 consumes exact filtered reference before its own filtering")
    print("TX64 PRED WITH TX32",count,"bytes",len(v),flush=True)
    for exe,args,suf in [("aomdec",["--i420","--rawvideo","--threads=1","-o",str(f)+".aom",str(f)],"aom"),("dav1d",["-q","--threads","1","--strict","1","--muxer","yuv","-i",str(f),"-o",str(f)+".dav"],"dav")]:
        p=subprocess.run([str(bin_dir/exe)]+args,capture_output=True,timeout=30)
        need(p.returncode==0,(exe,p.stderr.decode(errors="replace")))
        data=Path(str(f)+"."+suf).read_bytes()
        if data!=y:print("MISMATCH",exe,next((i for i,(a,b) in enumerate(zip(data,y)) if a!=b),None),flush=True)
        need(data==y,"decoder "+exe)
    report=dict(geometry=G,qindex=160,independent_split=count,bytes=len(v),input_sha256=sha(src),ivf_sha256=sha(v),recon_sha256=sha(y),dual_decoder_exact=True)
    if filtered:report.update(frames=3,deblock=filters,filtered_last_verified=True,pre_filter_sha256=p1["deblock"]["pre_filter_sha256"],post_filter_sha256=p1["deblock"]["post_filter_sha256"])
    (out/"report.json").write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
    print(report,flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--native",type=Path);p.add_argument("--out",type=Path);p.add_argument("--bin-dir",type=Path);p.add_argument("--deblock",action="store_true")
    a=p.parse_args()
    if a.native:LIB=a.native;unittest.main(argv=[sys.argv[0]],verbosity=2)
    else:smoke(a.out,a.bin_dir,a.deblock)
