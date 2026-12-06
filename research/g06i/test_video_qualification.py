"""Host tests for the bounded I02 video evidence path."""
import copy,json,math,struct,tempfile,unittest
from pathlib import Path
from video_qualification import prepare,quality,ivf_info,frame_size,sha,file_sha,PROFILES
HERE=Path(__file__).resolve().parent
RESULT=HERE/'results/hw-r2-slice25-host'

class Tests(unittest.TestCase):
    def test_actual_native_ivf(self):
        v=(RESULT/'output.ivf').read_bytes();r=json.loads((RESULT/'quality.json').read_text());i=ivf_info(v,(1920,1080),4)
        self.assertEqual(i,r['rate']);self.assertEqual(sha(v),r['ivf_sha256']);self.assertEqual(r['keys'],[0,2]);self.assertFalse(r['input']['resize']);self.assertFalse(r['physical_cuda']);self.assertFalse(r['rate_control_qualified']);self.assertTrue(r['dual_decoder_exact'])
    def test_lossy_quality(self):
        g=(640,384);n=2;size=frame_size(g);raw=bytes(size*n);y=bytearray(raw);y[0]=10;y[g[0]*g[1]]=20;y[size-1]=30;r=quality(raw,y,g,n)
        self.assertEqual(r['frame_plane_sse'],[[100,400,900],[0,0,0]]);self.assertEqual(r['all_samples']['sse'],1400);self.assertAlmostEqual(r['all_samples']['psnr_db'],10*math.log10(255**2*size*n/1400));self.assertFalse(r['all_samples']['lossless'])
    def test_exact_quality(self):
        g=(640,384);n=2;raw=bytes(frame_size(g)*n);r=quality(raw,raw,g,n);self.assertTrue(r['all_samples']['lossless']);self.assertIsNone(r['all_samples']['psnr_db'])
        with self.assertRaises(ValueError):quality(raw,raw[:-1],g,n)
    def test_ivf_reject(self):
        v=(RESULT/'output.ivf').read_bytes();g=(1920,1080)
        for data in (v[:-1],v+b'x',b'FAIL'+v[4:],v[:12]+struct.pack('<HH',640,384)+v[16:],v[:36]+struct.pack('<Q',1)+v[44:]):
            with self.subTest(size=len(data)),self.assertRaises(ValueError):ivf_info(data,g,4)
        with self.assertRaises(ValueError):ivf_info(v,g,3)
    def test_source_bounds(self):
        src=RESULT/'synthetic1080.mkv';h=file_sha(src)
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/'out'
            for args in [('0'*64,(1920,1080),4,False),(h,(1920,1080),5,False),(h,(640,384),2,False)]:
                with self.subTest(args=args),self.assertRaises(ValueError):prepare(src,args[0],out,args[1],args[2],'synthetic',resize=args[3])
                self.assertFalse(out.exists())
            r=prepare(src,h,out,(640,384),2,'synthetic',resize=True);self.assertTrue(r['resize']);self.assertEqual(r['bytes'],737280)
if __name__=='__main__':unittest.main(verbosity=2)
