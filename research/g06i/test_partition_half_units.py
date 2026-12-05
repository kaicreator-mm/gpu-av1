"""Mixed-size half-pel motion syntax, native interpolation and search."""
import argparse,sys,unittest
from pathlib import Path
from encode_cli import NativeCPU,execute
from test_partition_motion import G,source,shifted
from subpel import partition_scalar,partition_params,refine_partition
import adaptive_partition as ap
import partition_mv as pm
import mv_contract as mv
import ac_wire as ac
from check_wire import Ent
class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.n=NativeCPU(LIB,G,max_frames=8)
        cls.ref=source(G)
    def test_prediction(self):
        for size in (32,64):
            for x,y,v in ((0,0,(4,12)),(4,4,(-12,4)),(4,4,(8,-8)),(4,4,(0,0)),(18,10,(-4,-12))):
                for p in range(3):
                    self.assertEqual(self.n.predict_partition(self.ref,G,p,x,y,size,v),partition_scalar(self.ref,G,p,x,y,size,v))
    def test_motion_syntax(self):
        for radius in (16,32):
            for d in range(-radius*8,radius*8+1,4):
                for v in ((d,4),(4,d)):
                    for pred in ((0,0),(-4,8)):
                        info=dict(new_ctx=2,num=2,drl=[0],pred=pred)
                        rows=[]
                        for r in pm.symbols(info,v,radius,True):
                            ap.add(rows,r["field"],r["value"],r["cdf"],0,0,0)
                        b,_=ac.entropy(rows,G,partition=True,partition_motion=True)
                        # ac.entropy emits OBU, not bare tile.
                        from check_wire import obu
                        e=Ent(obu(b)[0][1])
                        self.assertEqual(pm.read(e,info,radius,True),v)
                        e.end()
    def test_refine(self):
        for size in (32,64):
            x=y=4;v=(4,-4);raw=bytearray(self.ref)
            for p in range(3):
                off,w,_,px,py,n,_,_=partition_params(G,p,x,y,size,v)
                a=partition_scalar(self.ref,G,p,x,y,size,v)
                for j in range(n):raw[off+(py+j)*w+px:off+(py+j)*w+px+n]=bytes(a[j*n:(j+1)*n])
            self.assertEqual(refine_partition(self.n,bytes(raw),self.ref,G,x,y,size,(16,-16),16),v)
    def test_domains(self):
        self.assertTrue(pm.legal((4,4),0,0,32,G,16,True))
        self.assertFalse(pm.legal((4,4),0,0,32,G,16))
        self.assertFalse(pm.legal((-4,0),0,0,32,G,16,True))
        with self.assertRaises(RuntimeError):self.n.predict_partition(self.ref,G,0,0,0,32,(-4,0))
        with self.assertRaises(RuntimeError):execute(None,None,None,None,adaptive_inter=True,half=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--native",required=True,type=Path)
    LIB=p.parse_args().native;unittest.main(argv=[sys.argv[0]],verbosity=2)
