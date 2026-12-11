import unittest
from unittest.mock import patch
import encode_cli
from pathlib import Path
from types import SimpleNamespace
from wide_quantizer import private_module
path=next(p for d in (Path(__file__).resolve().parent,*Path(__file__).resolve().parents) if (p:=d/"research/g06f/f01/adaptive_partition.py").is_file())
ap=private_module(SimpleNamespace(__file__=str(path)),"test_byte_partition")
from test_gpu_av1_file_cli import FileTests
from gpu_av1_cli import read_config

class PixelTests(unittest.TestCase):
    def test_reference_blocks(self):
        g=(1920,1088);raw=bytes(range(256))*(g[0]*g[1]*3//2//256)
        for p in range(3):
            for n in (16,32):
                for x,y in ((0,0),(32,32),(100,100)):
                    a=ap.reference_prediction(raw,g,p,x,y,n)
                    b=ap.reference_prediction(raw,g,p,x,y,n,byte_pixels=True)
                    self.assertEqual(bytes(a),b)
    def test_prepare_numeric_identity(self):
        class Native:
            qindex=208
            d01_byte_pixels=False
            def inter_table(self,n):return [(-2,-2),(0,0),(2,2)]
            def sse(self,n,a,b):return sum((x-y)**2 for x,y in zip(a,b))
            def adaptive_anchor(self,n,src,pred,candidates,ordinal):
                pixels=[pred]*n*n if type(pred) is int else list(pred)
                coeff=[0]*min(n,32)**2;coeff[0]=1;coeff[1]=2
                return self.sse(n,src,pixels),1,pixels,coeff
        n=Native()
        for size in (16,32,64):
            src=[99]*size*size
            for pred in (100,[100]*size*size):
                args=(size,0,0,0,0,0,{},True)
                n.d01_byte_pixels=False;a=ap.prepare_candidates(n,src,pred,*args)
                n.d01_byte_pixels=True;b=ap.prepare_candidates(n,bytes(src),pred,*args)
                for key in ('src','prediction'):self.assertEqual(bytes(a.pop(key)),b.pop(key))
                self.assertEqual(a,b)
class Manifest(FileTests):
    def test_byte_pixels_scope(self):
        self.c.update(byte_pixels=True)
        with self.assertRaisesRegex(ValueError,'byte pixels scope'):read_config(self.manifest,self.write())
        self.c.update(gop=120,route='rolling-motion')
        self.assertIs(read_config(self.manifest,self.write())['byte_pixels'],True)
