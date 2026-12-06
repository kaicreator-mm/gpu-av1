"""Development unit tests, no full video/physical GPU/quality matrix."""
import argparse,sys,unittest
from pathlib import Path
from encode_cli import NativeCPU,execute
import adaptive_partition as ap
import ac_wire as ac
import inverse_scalar as scalar
import check_wire
from extract_partition_cdf import extract
from extract_cdf_tables import parse_c_array
G=(192,256)
class PartitionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.native=NativeCPU(LIB,G)
    def test_pinned_tables(self):
        self.assertEqual(ap.T,extract(SPEC))
        scan=parse_c_array((SPEC/"10.additional.tables.md").read_text(),"Default_Scan_16x16")
        self.assertEqual(ac.scan_for(16),scan[:16])
    def test_native_16(self):
        n=self.native
        for qi in (128,160):
            n.set_quantizer(qi)
            for q in (-1023,-17,0,17,1023):
                for mixed in (False,True):
                    v=[0]*256;v[0]=q
                    if mixed:
                        for i,p in enumerate(ac.scan_for(16)[1:5]):v[p]=(-1)**i*(i+2)
                    b=dict(size=16,qindex=qi,ordinal=0,coeff=v,prediction=[(i*13)%256 for i in range(256)])
                    self.assertEqual(n.candidates([b])[0],scalar.inverse(b))
        n.set_quantizer(128)
    def test_profiles(self):
        for size,p in ((64,0),(32,0),(32,1),(16,1)):
            for a,l in (([(0,0)],[(0,0)]), ([(3,1),(7,2)],[(2,2),(2,2)]), ([(2,1)],[(0,0)])):
                prof=ap.profile(size,p,a,l)
                self.assertEqual(prof["skip_ctx"],0 if not p else 7+int(any(x[0] or x[1] for x in a))+int(any(x[0] or x[1] for x in l)))
                score=sum((v[1]==2)-(v[1]==1) for v in a+l)
                self.assertEqual(prof["sign_ctx"],1 if score<0 else 2 if score>0 else 0)
                for q in (0,-50,21):
                    v=[0]*min(size,32)**2;v[0]=q
                    if q:
                        for j,pos in enumerate(ac.scan_for(size)[1:]):v[pos]=(-1)**j*(j+1)
                    rows,ctx=ap.tx_rows(v,p,0,0,0,prof)
                    obu,_=ac.entropy(rows)
                    e=check_wire.Ent(check_wire.obu(obu)[0][1])
                    self.assertEqual(ap.read_coeff(e,p,prof),(v,ctx));e.end()
    def test_legacy_rows(self):
        for p,size in ((0,64),(1,32)):
            v=[0]*1024;v[0]=-21;v[1]=4;v[32]=-13
            a=[[0] for _ in range(3)];l=[0]*3;ad=[[0] for _ in range(3)];ld=[0]*3;rows=[]
            ac.encode_txb(v,p,0,0,0,a,l,ad,ld,rows)
            new,_=ap.tx_rows(v,p,0,0,0,ap.profile(size,p,[(0,0)],[(0,0)]))
            self.assertEqual(rows,new)
    def test_partition_choice_and_isolation(self):
        w,h=G
        for textured in (False,True):
            raw=bytes(40+((x//32+y//32)%2)*170 if textured else 128 for y in range(h) for x in range(w))
            src=(raw,bytes([128])*(w*h//4),bytes([128])*(w*h//4))
            out=[bytearray(len(p)) for p in src];cells={}
            t,costs=ap.choose_sb(src,out,cells,G,0,0,0,self.native)
            self.assertEqual(len(t.leaves),4 if textured else 1)
            self.assertEqual(cells,{})
            self.assertFalse(any(out[0]))
            self.assertEqual(t.sse+self.native.rd_lambda*ap.rate(t.rows),min(costs)[0])
            t.commit();self.assertEqual(len(cells),4)
            with self.assertRaises(RuntimeError):t.commit()
    def test_mixed_key_tile(self):
        w,h=G
        raw=bytes(40+((x//32+y//32)%2)*170 if (x//64+y//64)%2 else 128 for y in range(h) for x in range(w))
        raw+=bytes([128])*(w*h//2)
        tile,rec,ledger=ap.encode_frame(raw,0,self.native,G)
        y,vec,stats=ap.parse_key(check_wire.obu(tile)[0][1],0,lambda b:self.native.candidates([b])[0],G,128)
        self.assertEqual(rec,y);self.assertEqual(stats["partitions"],[b["split"] for b in ledger["blocks"]])
        self.assertIn(True,stats["partitions"]);self.assertIn(False,stats["partitions"])
        self.assertIn(16,stats["transform_sizes"]);self.assertIn(64,stats["transform_sizes"])
        self.assertEqual(ledger["sse"],sum((a-b)**2 for a,b in zip(raw,rec)))
        expected=[]
        for sb in ledger["blocks"]:
            for leaf in sb["leaves"]:
                for p in leaf["planes"]:
                    v=[0]*min(p["size"],32)**2
                    for pos,q in p["nonzero"]:v[pos]=q
                    expected.append(v)
        self.assertEqual(vec,expected)
    def test_unsupported_combinations(self):
        for kw in (dict(adaptive=True,directional=True),dict(adaptive=True,visible_geometry=(1920,1080),intra_tx=True,directional=True)):
            with self.assertRaisesRegex(RuntimeError,"DC intra"):
                execute(None,None,None,None,**kw)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--native",type=Path,required=True);p.add_argument("--spec-dir",type=Path,required=True)
    a=p.parse_args();LIB=a.native;SPEC=a.spec_dir
    unittest.main(argv=[sys.argv[0]],verbosity=2)
