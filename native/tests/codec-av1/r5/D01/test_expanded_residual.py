import ctypes as C,os,random,unittest
from pathlib import Path
class Expanded(unittest.TestCase):
    def test_projector_reference(self):
        fn=C.CDLL(os.environ['D01_EXPANDED_LIB']).d01_project_prefix
        I=C.c_int32;L=C.c_int64;P=C.POINTER(I)
        fn.argtypes=[I,C.c_void_p,C.c_void_p,P,C.POINTER(L),I,I,P];fn.restype=I
        rng=random.Random(1128)
        def rnd(n,d):return (n+d//2)//d if n>=0 else -((-n+d//2)//d)
        for n in (16,32,64):
            size=n*n
            for count,cap in ((15,63),(31,63),(31,255)):
                for _ in range(4):
                    a=rng.randbytes(size);b=rng.randbytes(size)
                    basis=[[rng.randrange(-8,9) for _ in range(size)] for _ in range(count)]
                    norms=[sum(x*x for x in row) for row in basis]
                    resid=[x-y for x,y in zip(a,b)];want=[]
                    for row,norm in zip(basis,norms):
                        q=max(-cap,min(cap,rnd(32*sum(x*y for x,y in zip(resid,row)),norm)))
                        want.append(q)
                        if q:resid=[x-rnd(q*y,32) for x,y in zip(resid,row)]
                    bas=(I*(size*count))(*(x for row in basis for x in row));ns=(L*count)(*norms);out=(I*count)()
                    self.assertEqual(fn(n,a,b,bas,ns,count,cap,out),0);self.assertEqual(list(out),want)
                    ns[0]+=1;self.assertNotEqual(fn(n,a,b,bas,ns,count,cap,out),0)
        self.assertNotEqual(fn(16,None,None,None,None,31,255,None),0)
