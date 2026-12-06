"""Restricted two-depth inter luma transform tree, actual AV1 wire tests."""
import argparse,json,subprocess,sys,unittest
from pathlib import Path
from encode_cli import NativeCPU,build,execute,need,sha
import adaptive_partition as ap
import tx_tree as tree
import check_wire
G=(640,384)

def fixture():
    w,h=G;ref=bytes([128])*(w*h*3//2);raw=bytearray(ref)
    for y in range(h):
        for x in range(w):
            k=(x//64+y//64)%3
            if k==0:continue
            q=(y//32%2)*2+x//32%2
            d=(18,-20,26,-24)[q]
            if k==1 or q==0:d=(25,-25,19,-19)[(y//16%2)*2+x//16%2]
            raw[y*w+x]=128+d
    return ref,bytes(raw)

def summary(ledger):
    leaves=[b for sb in ledger["blocks"] for b in sb["leaves"]]
    trees=[b["planes"][0]["transforms"] for b in leaves if "transforms" in b["planes"][0]]
    return dict(tx16=sum(t["size"]==16 for ts in trees for t in ts),
        mixed_depth=sum({t["size"] for t in ts}=={16,32} for ts in trees),
        trees=len(trees),prediction32=sum(b["size"]==32 for b in leaves))

class Units(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.n=NativeCPU(LIB,G,qindex=160)
    def test_tree_syntax(self):
        t=ap.Trial([],{},G,0,0,1)
        split=(None,)*4
        for root,shape,count,flags in ((32,split,4,5),(64,(split,)*4,16,5),(64,(split,None,None,None),7,5),(64,None,1,1)):
            rows,leaves=tree.symbols(t,0,0,root,shape)
            self.assertEqual(len(leaves),count);self.assertEqual(len(rows),flags)
            self.assertEqual(sum(s*s for x,y,s in leaves),root*root)
            class Reader:
                def __init__(self):self.rows=iter(rows)
                def read(self,cdf):
                    r,c=next(self.rows);assert c==cdf;return r["symbol"]
            self.assertEqual(tree.read(Reader(),t,0,0,root),leaves)
    def test_tree_rate_reuse(self):
        from unittest.mock import patch
        t=ap.Trial([],{},G,0,0,1);root=tree.symbols(t,0,0,64,None)[0]
        split=(None,)*4
        choices=[dict(tree_rows=tree.symbols(t,0,0,64,s)[0]) for s in ((split,)*4,(split,None,None,None),(None,)*4)]
        expected=[ap.rate(c["tree_rows"])-ap.rate(root) for c in choices]
        with patch.object(ap,"rate",wraps=ap.rate) as counted:
            cost=ap.TreeRateDelta(root)
            for _ in range(12):self.assertEqual([cost(c) for c in choices],expected)
            self.assertEqual(counted.call_count,1+len(choices))
        # Separate evaluation cannot reuse a prior context's syntax cost.
        t2=ap.Trial([],{},G,0,0,1);other=tree.symbols(t2,0,0,32,None)[0]
        fresh=ap.TreeRateDelta(other)
        self.assertEqual(fresh(choices[0]),ap.rate(choices[0]["tree_rows"])-ap.rate(other))
    def test_contexts(self):
        t=ap.Trial([],{},G,0,0,1);local={}
        tree.mark(local,0,0,16,(5,1));tree.mark(local,1,0,16,(1,2))
        self.assertEqual(tree.profile(t,local,0,1,16,32)["skip_ctx"],3)
        self.assertEqual(tree.profile(t,local,0,1,16,32)["sign_ctx"],1)
        self.assertEqual(tree.profile(t,local,0,1,32,64)["sign_ctx"],0)
    def test_reconstruction(self):
        ref,raw=fixture()
        tile,rec,l=ap.encode_frame(raw,1,self.n,G,ref,True,tx_select=2)
        got,_,stats=ap.parse_key(check_wire.obu(tile)[0][1],1,lambda d:self.n.candidates([d])[0],G,160,ref,tx_select=2)
        self.assertEqual(got,rec)
        self.assertEqual(stats["tx_grid"],l["tx_grid"])
        s=summary(l);self.assertGreater(s["tx16"],0);self.assertGreater(s["mixed_depth"],0)
    def test_guard(self):
        with self.assertRaises(RuntimeError):execute(None,None,None,None,adaptive_inter=True,tx_select=2,visible_geometry=(1920,1080),half=True)

def smoke(out,bin_dir,filtered=False):
    out.mkdir(parents=True,exist_ok=False)
    lib,motion,_=build(out/"build")
    n=NativeCPU(lib,G,max_frames=8,qindex=160)
    ref,raw=fixture();src=ref+raw
    filters=dict(deblock_level=32,deblock_chroma=24,deblock_sharpness=2) if filtered else {}
    if filtered:
        import deblock
        _,pre,ledger=ap.encode_frame(raw,1,n,G,ref,True,tx_select=2)
        splits=[b["split"] for b in ledger["blocks"]]
        last=deblock.apply(pre,G,splits,32,24,2,tx_grid=ledger["tx_grid"])
        need(pre!=last,"active filter")
        src+=last
    v,y,l,_=execute(src,(0,),n,motion,adaptive=True,adaptive_inter=True,tx_select=2,rd_zero=True,**filters)
    f=out/"tx16.ivf";f.write_bytes(v)
    rec,fs,_=check_wire.parse(v,"motion",lambda d:n.candidates([d])[0],G,max_frames=8,qindex=160,adaptive=True,adaptive_inter=True,tx_select=2,**filters)
    need(rec==y,"internal reconstruction")
    need(fs[1]["stats"]["tx_grid"]==l["frames"][1]["tx_grid"],"parsed grid matches selected grid")
    if filtered:
        p1,p2=l["frames"][1:]
        need(p1["deblock"]["pre_filter_sha256"]!=p1["deblock"]["post_filter_sha256"],"active filter")
        need(p1["deblock"]["reference_sha256"]==sha(last)==p2["reference_sha256"],"filtered LAST")
        need(p2["deblock"]["pre_filter_sha256"]==sha(last),"exact P2 pre-filter reconstruction")
    counts=summary(l["frames"][1]);print("TREE",counts,len(v),flush=True)
    need(counts["tx16"]>0 and counts["mixed_depth"]>0,"actual TX16/mixed selection")
    for exe,args,suf in [("aomdec",["--i420","--rawvideo","--threads=1","-o",str(f)+".aom",str(f)],"aom"),("dav1d",["-q","--threads","1","--strict","1","--muxer","yuv","-i",str(f),"-o",str(f)+".dav"],"dav")]:
        p=subprocess.run([str(bin_dir/exe)]+args,capture_output=True,timeout=30)
        need(p.returncode==0,(exe,p.stderr.decode(errors="replace")))
        data=Path(str(f)+"."+suf).read_bytes()
        if data!=y:print("MISMATCH",exe,next((i for i,(a,b) in enumerate(zip(data,y)) if a!=b),None),flush=True)
        need(data==y,"decoder "+exe)
    report=dict(geometry=G,qindex=160,bytes=len(v),input_sha256=sha(src),ivf_sha256=sha(v),recon_sha256=sha(y),dual_decoder_exact=True,**counts)
    if filtered:report.update(frames=3,deblock=filters,filtered_last_verified=True,pre_filter_sha256=p1["deblock"]["pre_filter_sha256"],post_filter_sha256=p1["deblock"]["post_filter_sha256"])
    (out/"report.json").write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
    print(report,flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--native",type=Path);p.add_argument("--out",type=Path);p.add_argument("--bin-dir",type=Path);p.add_argument("--deblock",action="store_true")
    a=p.parse_args()
    if a.native:LIB=a.native;unittest.main(argv=[sys.argv[0]],verbosity=2)
    else:smoke(a.out,a.bin_dir,a.deblock)
