"""Focused development units for the aligned, zero-MV inter partition profile."""
import argparse,sys,unittest
from pathlib import Path
from encode_cli import NativeCPU,execute
import adaptive_partition as ap
import ac_wire as ac
import check_wire
import inter_wire as inter
G=(192,256)
class InterPartitionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.native=NativeCPU(LIB,G)
    def test_contexts(self):
        for x,y,nc,rc in ((0,0,0,1),(1,0,3,2),(0,1,3,2),(1,1,5,2)):
            rows=ap.inter_mode_rows(x,y,1)
            self.assertEqual([r["symbol"] for r,c in rows],[1,0,0,0,1,0])
            self.assertEqual(rows[1][1],(inter.SINGLE_REF[rc][0],32768))
            self.assertEqual(rows[-2][1],(ap.mv.NEW[nc],32768))
    def test_inter_transform_type(self):
        for n,p in ((64,0),(32,0),(32,1),(16,1)):
            prof=ap.profile(n,p,[(0,0)],[(0,0)],True)
            for q in (0,21):
                v=[0]*min(n,32)**2;v[0]=q
                rows,_=ap.tx_rows(v,p,0,0,1,prof)
                fields=[r["field"] for r,_ in rows]
                self.assertEqual("inter_tx_type" in fields,bool(q and n==32 and p==0))
                if "inter_tx_type" in fields:
                    self.assertEqual(fields[:3],["all_zero","inter_tx_type","eob_pt_1024"])
                    self.assertEqual(rows[1][0]["symbol"],1)
                    self.assertEqual(tuple(rows[1][1]),(748,32768))
    def test_native_inter16(self):
        n=self.native
        for qi in (128,160):
            n.set_quantizer(qi)
            levels=n.inter_table(16)
            self.assertEqual(len(levels),len(set(r for r,q in levels)))
            pred=[(i*11)%256 for i in range(256)]
            src=[min(255,v+17) for v in pred]
            pairs=levels[0:2]+[(0,0),min(levels,key=lambda r:abs(r[0]-17))]
            expected=min((sum((s-max(0,min(255,p+r)))**2 for s,p in zip(src,pred)),abs(q),q,r) for r,q in pairs)
            self.assertEqual(n.inter_score(16,src,pred,pairs),expected)
        n.set_quantizer(128)
    def test_zero_and_split(self):
        w,h=G
        ref=bytes([128])*(w*h*3//2)
        for changed in (False,True):
            raw=bytes(128 if not changed else 45+170*((x//32+y//32)%2) for y in range(h) for x in range(w))+ref[w*h:]
            src=(raw[:w*h],raw[w*h:w*h*5//4],raw[w*h*5//4:])
            cells={};out=[bytearray(len(p)) for p in src]
            t,costs=ap.choose_sb(src,out,cells,G,0,0,1,self.native,ref,True)
            self.assertEqual(len(t.leaves),4 if changed else 1)
            self.assertEqual(cells,{})
            self.assertFalse(any(out[0]))
            if not changed:self.assertTrue(t.leaves[0]["skip"])
            self.assertEqual(t.sse+self.native.rd_lambda*ap.rate(t.rows),min(costs)[0])
            t.commit();self.assertEqual(len(cells),4)
    def test_mixed_inter_tile(self):
        w,h=G
        ref=bytes((i*13+i//w*7)%190+32 for i in range(w*h*3//2))
        src=bytearray(ref)
        # Strong local change in selected SBs, unchanged outside.
        for y in range(h):
            for x in range(w):
                if (x//64+y//64)%2:
                    src[y*w+x]=max(0,min(255,ref[y*w+x]+(60 if (x//32+y//32)%2 else -60)))
        raw=bytes(src)
        tile,rec,ledger=ap.encode_frame(raw,1,self.native,G,ref,True)
        y,vec,stats=ap.parse_key(check_wire.obu(tile)[0][1],1,lambda b:self.native.candidates([b])[0],G,128,ref)
        self.assertEqual(rec,y)
        self.assertEqual(stats["partitions"],[b["split"] for b in ledger["blocks"]])
        self.assertIn(True,stats["partitions"]);self.assertIn(False,stats["partitions"])
        self.assertEqual(ledger["sse"],sum((a-b)**2 for a,b in zip(raw,rec)))
        self.assertEqual(ledger["reference_sha256"],inter.sha(ref))
        expected=[]
        for b in ledger["blocks"]:
            for leaf in b["leaves"]:
                for p in leaf["planes"]:
                    v=[0]*min(p["size"],32)**2
                    for pos,q in p["nonzero"]:v[pos]=q
                    expected.append(v)
        self.assertEqual(vec,expected)
    def test_invalid_combinations(self):
        for kw in (dict(half=True),dict(visible_geometry=(1920,1080),partition_motion=True,half=True,deblock_level=8),dict(cubin=b"gpu")):
            with self.assertRaisesRegex(RuntimeError,"aligned adaptive backend"):
                execute(None,None,None,None,adaptive_inter=True,**kw)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--native",type=Path,required=True)
    LIB=p.parse_args().native;unittest.main(argv=[sys.argv[0]],verbosity=2)
