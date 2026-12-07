import argparse,random,unittest,sys
from pathlib import Path
from hashlib import sha256
from encode_cli import NativeCPU
import adaptive_partition as ap
import tx_tree as tree
import ac_wire as ac
from native_coeff_plan import load,rows,coefficient_plan
class Tests(unittest.TestCase):
    def test_full_rows(self):
        r=random.Random(54);count=0
        for n in (16,32,64):
            for p in (0,1,2):
                for inter in (False,True):
                    for eob in range(17):
                        for _ in range(3):
                            v=[0]*min(n,32)**2
                            for k in ac.scan_for(n)[:eob]:v[k]=r.randint(-1023,1023) if k==0 else r.randint(-63,63)
                            if eob and not v[ac.scan_for(n)[eob-1]]:v[ac.scan_for(n)[eob-1]]=1
                            a=[(r.randrange(2),r.randrange(3))];l=[(r.randrange(2),r.randrange(3))]
                            if n==16 and p==0:
                                t=ap.Trial([],{},(640,384),0,0,2)
                                prof=tree.profile(t,{(5,6):(16,a[0]),(4,7):(16,l[0])},5,7,16,32)
                                if not inter:prof.pop("tx_type_cdf")
                            else:prof=ap.profile(n,p,a,l,inter)
                            self.assertEqual(rows(MOD,v,p,5,7,2,prof),ap.tx_rows(v,p,5,7,2,prof));count+=1
        self.assertEqual(count,918)
    def test_bad_inputs(self):
        p=ap.profile(32,0,[(0,0)],[(0,0)])
        for pos,val in ((0,1024),(1,64),(31,1),(0,False),(2,0.0)):
            v=[0]*1024;v[pos]=val
            with self.assertRaises(RuntimeError):rows(MOD,v,0,0,0,0,p)
        with self.assertRaises(RuntimeError):rows(MOD,[0]*256,0,0,0,0,p)
    def test_scope(self):
        p=ap.profile(32,0,[(0,0)],[(0,0)]);v=[0]*1024;v[0]=-1023
        old=ap.tx_rows;expect=old(v,0,0,0,0,p)
        with coefficient_plan(LIB,SHA) as s:self.assertEqual(ap.tx_rows(v,0,0,0,0,p),expect);self.assertEqual(s["calls"],1)
        self.assertIs(ap.tx_rows,old)
        with self.assertRaises(RuntimeError):load(LIB,"0"*64)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--library",type=Path,required=True);LIB=p.parse_args().library;SHA=sha256(LIB.read_bytes()).hexdigest();MOD=load(LIB,SHA);unittest.main(argv=[sys.argv[0]],verbosity=2)
