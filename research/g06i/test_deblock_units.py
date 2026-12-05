"""Focused deblock arithmetic, edge map and conditional header tests."""
import sys,unittest
import deblock as d
from encode_cli import execute
from codec_aligned import codec
import check_wire
class Tests(unittest.TestCase):
    def test_thresholds(self):
        self.assertEqual(d.thresholds(32,0),(32,100,2))
        self.assertEqual(d.thresholds(32,4),(5,73,2))
        self.assertEqual(d.thresholds(32,7),(2,70,2))
        for args in ((0,1,0),(64,0,0),(1,0,8),(-1,0,0)):
            with self.assertRaises(ValueError):d.config(*args)
    def test_wide(self):
        a=bytearray([100]*8+[116]*8)
        d.sample_filter(a,8,1,False,32,0)
        self.assertEqual(list(a),[100,100,101,102,103,104,105,107,109,111,112,113,114,115,116,116])
        b=bytearray([100]*8+[116]*8)
        d.sample_filter(b,8,1,True,32,0)
        self.assertEqual(list(b[5:11]),[100,102,106,110,114,116])
    def test_narrow_and_reject(self):
        a=bytearray([100,100,100,101,100,101,100,100,116,116,117,117,117,117,117,117])
        # Force nonflat p-side but satisfy adjacent threshold.
        a[5]=104
        d.sample_filter(a,8,1,False,32,0)
        self.assertEqual(a[7:9],bytes([106,110]))
        b=bytearray([0]*8+[255]*8);old=bytes(b)
        d.sample_filter(b,8,1,False,63,0);self.assertEqual(bytes(b),old)
    def test_map(self):
        self.assertEqual(d.edge_map((128,64),[False,True]),[(0,-1),(0,-1),(1,0),(1,1),(0,-1),(0,-1),(1,2),(1,3)])
        with self.assertRaises(ValueError):d.edge_map((128,64),[True])
    def test_frame(self):
        g=(128,64);w,h=g
        raw=bytes(100+16*(x//32%2) for y in range(h) for x in range(w))+bytes([128])*(w*h//2)
        self.assertIs(d.apply(raw,g),raw)
        whole=d.apply(raw,g,level=32);split=d.apply(raw,g,[True,False],32)
        self.assertEqual(whole[31:33],raw[31:33])
        self.assertNotEqual(split[31:33],raw[31:33])
        self.assertEqual(whole[w*h:],raw[w*h:])
        self.assertEqual(split[w*h:],raw[w*h:])
    def test_headers(self):
        for level in (d.config(),d.config(24,12,3)):
            for typ,fn in enumerate((codec.prior.header,codec.inter.inter_header)):
                b,_=fn(160,level)
                self.assertEqual(check_wire.hdr(check_wire.obu(b)[0][1],160,level),typ)
        for fn in (codec.prior.header,codec.inter.inter_header):
            self.assertEqual(fn(128),fn(128,d.config()))
    def test_native1080_edge(self):
        w,h=1920,1080
        raw=(bytes([100])*64+bytes([116])*64)*15*h
        raw+=bytes([128])*(w*h//2)
        y=d.apply(raw,(w,h),level=32)
        self.assertEqual(len(y),len(raw))
        self.assertEqual(y[(h-1)*w:(h-1)*w+64],y[:64])
        self.assertNotEqual(y[(h-1)*w+63:(h-1)*w+65],raw[(h-1)*w+63:(h-1)*w+65])
        self.assertEqual(y[w*h:],raw[w*h:])
if __name__=="__main__":unittest.main(verbosity=2)
