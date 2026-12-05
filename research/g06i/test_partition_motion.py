"""Restricted mixed-block NEWMV development units and actual CPU smoke."""
import argparse,unittest,sys,json,subprocess
from pathlib import Path
from encode_cli import NativeCPU,build,execute,need,sha
import adaptive_partition as ap
import partition_mv as pm
import mv_contract as mv
import check_wire
G=(640,384)
def source(g):
    w,h=g
    return b"".join(bytes(40+(x*17+y*13+(x//11)*31+(y//7)*23+p*19)%176 for y in range(h//s) for x in range(w//s)) for p,s in enumerate((1,2,2)))
def shifted(ref,g,choices,half=False):
    w,h=g;out=bytearray(len(ref))
    for y in range(h//32):
        for x in range(w//32):
            v=choices(x,y)
            for p,s in enumerate((1,2,2)):
                n=32//s;pw=w//s;off=(0,w*h,w*h*5//4)[p]
                if half:
                    from subpel import partition_scalar
                    pred=partition_scalar(ref,g,p,x,y,32,v)
                else:pred=ap.reference_prediction(ref,g,p,x*n,y*n,n,v)
                for j in range(n):
                    pos=off+(y*n+j)*pw+x*n
                    out[pos:pos+n]=bytes(pred[j*n:(j+1)*n])
    return bytes(out)
class Units(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.n=NativeCPU(LIB,G)
    def test_search(self):
        raw=source(G)
        v=(16,32);x,y=3,3
        a=shifted(raw,G,lambda a,b:v if (a,b)==(x,y) else mv.ZERO)
        self.assertEqual(self.n.partition_search(a,raw,x,y,32,16),(v,0))
        self.assertFalse(pm.legal((-16,0),0,0,32,G,16))
    def test_stack(self):
        c={}
        self.assertEqual(pm.stack(lambda x,y:c.get((x,y)),0,0,64,G,16)["new_ctx"],0)
        for y in range(2):
            for x in range(2):c[x,y]=(64,0,[],(16,16))
        s=pm.stack(lambda x,y:c.get((x,y)),2,0,32,G,16)
        self.assertEqual((s["pred"],s["new_ctx"]),((16,16),2))
        self.assertEqual([r["field"] for r in pm.symbols(s,(16,16),16)],["new_mv","mv_joint"])
    def test_mixed_neighbors(self):
        a=(16,16);b=(16,32);z=mv.ZERO
        cells={(x,y):(32,0,[],v) for x,y,v in ((2,1,a),(3,1,b),(1,2,b),(1,3,b),(1,1,z),(4,1,a))}
        info=pm.stack(lambda x,y:cells.get((x,y)),2,2,64,G,16)
        self.assertEqual(info["new_ctx"],4)
        self.assertEqual(info["pred"],b)
        self.assertEqual(info["stack"],[b,a,z])
        self.assertEqual(info["drl"],[0,1,0])
    def test_fixed_stack_equivalence(self):
        w,h=G;c={};old={}
        for y in range(h//64):
            for x in range(w//64):
                a=mv.stack(old,x,y,G)
                b=pm.stack(lambda i,j:c.get((i,j)),2*x,2*y,64,G,16)
                for k in ("num","pred","new_ctx","weights","drl"):self.assertEqual(a[k],b[k],(x,y,k))
                v=(16 if y<h//64-1 else -16,16 if x<w//64-1 else -16) if (x+y)%3 else mv.ZERO
                old[x,y]=("NEWMV" if v!=mv.ZERO else "GLOBALMV",v)
                for j in range(2):
                    for i in range(2):c[2*x+i,2*y+j]=(64,0,[],v)
    def test_incompatible(self):
        with self.assertRaisesRegex(RuntimeError,"requires adaptive inter"):
            execute(None,None,None,None,partition_motion=True)
def smoke(out,bin_dir,filtered=False,half=False,tx_select=False):
    out.mkdir(parents=True,exist_ok=False);lib,motion,_=build(out/"build");n=NativeCPU(lib,G,max_frames=8,qindex=160)
    w,h=G
    # Broad structured texture that survives sparse key reconstruction.
    raw=b"".join(bytes(40+((x//5)*7+(y//7)*11+p*13)%160 for y in range(h//s) for x in range(w//s)) for p,s in enumerate((1,2,2)))
    _,ref,key=ap.encode_frame(raw,0,n,G)
    filters=dict(deblock_level=32,deblock_chroma=24,deblock_sharpness=2) if filtered else {}
    if filtered:
        import deblock
        ref=deblock.apply(ref,G,[b["split"] for b in key["blocks"]],32,24,2)
    def choices(x,y):
        if (x//2+y//2)%3==0:return mv.ZERO
        dy=(12 if half else 16)*(1 if y<h//32-1 else -1);dx=(28 if half else 32)*(1 if x<w//32-1 else -1)
        return (dy,dx if x%2 else -dx) if 0<x<w//32-1 else (dy,dx)
    src=raw+shifted(ref,G,choices,half)
    opts=dict(adaptive=True,adaptive_inter=True,partition_motion=True,rd_zero=True,half=half,tx_select=tx_select,**filters)
    v,y,l,m=execute(src,(0,),n,motion,**opts)
    f=out/"motion.ivf";f.write_bytes(v)
    rec,fs,_=check_wire.parse(v,"motion",lambda b:n.candidates([b])[0],G,max_frames=8,qindex=160,**{k:opts[k] for k in ("adaptive","adaptive_inter","partition_motion","half","tx_select")},**filters)
    need(rec==y,"internal pixels")
    if filtered:
        need(l["frames"][0]["deblock"]["reference_sha256"]==sha(ref)==l["frames"][1]["reference_sha256"],"filtered motion reference")
    leaves=[leaf for b in l["frames"][1]["blocks"] for leaf in b["leaves"]]
    count=sum(leaf["mv"]!=[0,0] for leaf in leaves);split=sum(b["split"] for b in l["frames"][1]["blocks"])
    need(split>0 and count>0 and any(leaf["size"]==32 and leaf["mv"]!=[0,0] for leaf in leaves),"nonzero child coverage")
    fractional=sum(any(v%8 for v in leaf["mv"]) for leaf in leaves)
    if half:
        need(fractional>0 and any(leaf["size"]==32 and any(v%8 for v in leaf["mv"]) for leaf in leaves),"fractional child coverage")
    for a,b in zip(leaves,fs[1]["stats"]["partition_motion"]):
        need(all(a[k]==b[k] for k in ("x","y","size","mv","pred_mv","new_ctx")),"motion syntax parity")
    print("WIRE",len(v),"split",split,"nonzero",count,flush=True)
    for exe,args,suf in [("aomdec",["--i420","--rawvideo","--threads=1","-o",str(f)+".aom",str(f)],"aom"),("dav1d",["-q","--threads","1","--strict","1","--muxer","yuv","-i",str(f),"-o",str(f)+".dav"],"dav")]:
        p=subprocess.run([str(bin_dir/exe)]+args,capture_output=True,timeout=30)
        need(p.returncode==0,(exe,p.stderr.decode(errors="replace")))
        data=Path(str(f)+"."+suf).read_bytes()
        if data!=y:print("MISMATCH",exe,next((i for i,(a,b) in enumerate(zip(data,y)) if a!=b),None),flush=True)
        need(data==y,"decoder "+exe)
    report=dict(geometry=G,qindex=160,split_sbs=split,nonzero_leaves=count,bytes=len(v),input_sha256=sha(src),ivf_sha256=sha(v),recon_sha256=sha(y),dual_decoder_exact=True)
    if half:report.update(half_pel=True,fractional_leaves=fractional)
    if tx_select:report.update(tx_select=True,independent_split=sum(b["size"]==64 and "transforms" in b["planes"][0] for b in leaves))
    (out/"report.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    print("REPORT",report,flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--native",type=Path);p.add_argument("--out",type=Path);p.add_argument("--bin-dir",type=Path)
    p.add_argument("--deblock",action="store_true");p.add_argument("--half-pel",action="store_true");p.add_argument("--tx-select",action="store_true")
    a=p.parse_args()
    if a.native:LIB=a.native;unittest.main(argv=[sys.argv[0]],verbosity=2)
    else:smoke(a.out,a.bin_dir,a.deblock,a.half_pel,a.tx_select)
