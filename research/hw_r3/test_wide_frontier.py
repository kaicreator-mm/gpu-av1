"""Independent wide packing and mandatory fixed admission tests."""
import sys,unittest,struct
from dataclasses import replace
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"g06i"))
import encode_cli
import ac_wire as ac
from candidate_frontier import Request,plan
from wide_frontier import pack_wide,WIDE
G=(1920,1088)
def req(sb,p=0,root=64,dx=0,dy=0):
    x=2*(sb%30)+dx;y=2*(sb//30)+dy;n=root//2 if p else root
    v=[0]*min(n,32)**2;v[1]=1
    return Request(1,x,y,p,1530+sb*3+p,n,208,bytes(n*n),bytes(n*n),(tuple(v),),trial=(root,(0,0)),reference_epoch=0)
class Test(unittest.TestCase):
    def test_wide_layout(self):
        waves=tuple(tuple(req(sb,p) for p in range(3)) for sb in range(4))
        r,(data,n,tickets)=pack_wide(waves,G)
        self.assertEqual(len(r),12);self.assertEqual(len(tickets),12)
        self.assertEqual(n,sum(12+x.size*x.size for x in r))
        for i,t in enumerate(tickets):
            off,local,count,out=struct.unpack_from("<IIII",data,16*i)
            self.assertEqual((local,count,out),(0,1,t.offset))
            self.assertEqual(struct.unpack_from("<ii",data,off),(t.request.size,208))
        with self.assertRaises(RuntimeError):plan(r,ac.scan_for,ac.validate_coeff)
    def test_child(self):
        r=req(0);v=[0]*1024;v[1]=1
        child=replace(r,size=32,src=bytes(1024),pred=bytes(1024),vectors=(tuple(v),),trial=((64,(0,0)),(None,)*4),child=(0,0,64))
        self.assertEqual(len(pack_wide(((r,),(child,)),G)[0]),2)
        leaf=req(0,root=32,dx=1)
        self.assertEqual(len(pack_wide(((leaf,),),G)[0]),1)
        for bad in (replace(child,trial=((64,(0,0)),((None,)*4,None,None,None))),replace(child,reference_epoch=-1),replace(child,ordinal=1533)):
            with self.assertRaises(RuntimeError):pack_wide(((bad,),),G)
    def test_reject(self):
        r=req(0)
        for bad in ((),((r,),)*2,((r,),(req(4),)),((replace(r,trial=(64,(8,0))),),),((replace(r,ordinal=1533),),)):
            with self.subTest(bad=len(bad)):
                with self.assertRaises(RuntimeError):pack_wide(bad,G)
        waves=[]
        for sb in range(4):
            waves.append(tuple(req(sb,p) for p in range(3)))
            for dx,dy in ((0,0),(1,0),(0,1),(1,1)):
                waves.append(tuple(req(sb,p,32,dx,dy) for p in range(3)))
        with self.assertRaises(RuntimeError):pack_wide(tuple(waves),G)
if __name__=="__main__":unittest.main(verbosity=2)
