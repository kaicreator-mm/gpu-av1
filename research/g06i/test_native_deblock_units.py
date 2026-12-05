"""Native encode filter vs scalar parser: exact bytes, boundaries and ABI rejects."""
import ctypes as C
import os,random,unittest
from pathlib import Path
import deblock as scalar
from encode_cli import NativeCPU
class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # No inverse or quantizer setup needed to exercise the filter ABI.
        cls.lib=C.CDLL(str(Path(os.environ["GPU_AV1_NATIVE_LIB"]).resolve()))
        cls.native=NativeCPU.__new__(NativeCPU)
        cls.native.lib=cls.lib
    def compare(self,g,splits,raw,level,chroma,sharp):
        self.native.geometry=(1920,1088) if g==(1920,1080) else g
        expected=scalar.apply(raw,g,splits,level,chroma,sharp)
        actual=self.native.deblock(raw,g,splits,level,chroma,sharp)
        self.assertEqual(actual,expected)
        return actual
    def test_signed_and_wide_arithmetic(self):
        g=(192,256);w,h=g
        for mode in range(4):
            rng=random.Random(mode)
            raw=b""
            for s in (1,2,2):
                n=32//s;pw,ph=w//s,h//s
                raw+=bytes(max(0,min(255,96+((-1)**mode)*12*((x//n+y//n)%2)+
                    (rng.randrange(-mode,mode+1) if mode else 0))) for y in range(ph) for x in range(pw))
            for level,chroma,sharp in ((1,1,0),(16,12,3),(32,24,0),(63,63,7)):
                self.compare(g,[True]*12,raw,level,chroma,sharp)
    def test_partition_and_plane(self):
        g=(640,384);w,h=g
        raw=b"".join(bytes(96+16*((x//(32//s)+y//(32//s))%2) for y in range(h//s) for x in range(w//s)) for s in (1,2,2))
        splits=[i%3==0 for i in range(60)]
        for m in (None,splits):
            y=self.compare(g,m,raw,32,0,2)
            self.assertNotEqual(y,raw)
            self.assertEqual(y[w*h:],raw[w*h:])
            self.compare(g,m,raw,32,24,2)
    def test_hd_visible_and_aligned(self):
        for h in (1080,1088):
            g=(1920,h);w=g[0]
            raw=b"".join((bytes([100])*(64//s)+bytes([116])*(64//s))*15*(h//s) for s in (1,2,2))
            self.assertNotEqual(self.compare(g,None,raw,32,24,2),raw)
    def test_noop_and_invalid(self):
        g=(192,256);self.native.geometry=g
        raw=bytes([128])*(g[0]*g[1]*3//2)
        self.assertIs(self.native.deblock(raw,g,None,0,0,0),raw)
        for args in ((g,None,0,1,0),(g,[True],32,0,0),(g,[1]*12,32,0,0),((640,384),None,32,0,0),(g,None,64,0,0)):
            with self.assertRaises(RuntimeError):self.native.deblock(raw,*args)
    def test_c_abi_reject_before_mutation(self):
        g=(192,256);self.native.geometry=g
        raw=bytes([129])*(g[0]*g[1]*3//2)
        self.native.deblock(raw,g,None,1,0,0)
        fn=self.lib.deblock420;out=C.create_string_buffer(raw,len(raw))
        for count,split,level in ((11,bytes(12),32),(12,bytes([2])+bytes(11),32),(12,bytes(12),64)):
            self.assertNotEqual(fn(out,len(raw),*g,split,count,level,0,0),0)
            self.assertEqual(out.raw,raw)
if __name__=="__main__":unittest.main(verbosity=2)
