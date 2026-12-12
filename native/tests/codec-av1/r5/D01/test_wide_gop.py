import hashlib,io,json,struct,subprocess,tempfile,unittest
from pathlib import Path
from wide_gop import FRAME,groups,packets,stitch,calibration

class WideTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();cls.root=Path(cls.tmp.name)
        # Actual independent 1080p AV1 GOP, not a native encoder fixture.
        p=cls.root/'fixture.ivf'
        subprocess.run(['ffmpeg','-nostdin','-v','error','-f','lavfi','-i','color=c=blue:s=1920x1080:r=30','-frames:v','4','-c:v','libaom-av1','-cpu-used','8','-usage','realtime','-g','4','-lag-in-frames','0','-threads','2','-f','ivf',str(p)],check=True,timeout=30)
        cls.ivf=p.read_bytes();cls.raw=subprocess.check_output(['ffmpeg','-v','error','-threads','1','-c:v','libdav1d','-i',str(p),'-pix_fmt','yuv420p','-f','rawvideo','-'],timeout=30)
        assert len(cls.raw)==4*FRAME
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def encoder(self,raw,n):
        self.assertEqual(n,4);self.assertEqual(raw,self.raw)
        rows=[dict(index=j,key=j==0,recon_sha256=hashlib.sha256(self.raw[j*FRAME:(j+1)*FRAME]).hexdigest()) for j in range(n)]
        return self.ivf,self.raw,dict(frames=rows),dict(device=None)
    def test_group_bounds(self):
        for n in range(8,361):
            s=groups(n);self.assertEqual(sum(s),n);self.assertTrue(all(2<=k<=4 for k in s))
        self.assertEqual(groups(9),[4,3,2]);self.assertRaises(ValueError,groups,7)
    def test_ivf_bounds(self):
        self.assertEqual(len(packets(self.ivf,4)),4)
        for bad in (self.ivf+b'x',self.ivf[:-1],self.ivf[:36]+struct.pack('<Q',9)+self.ivf[44:]):
            with self.assertRaises(ValueError):packets(bad,4)
    def test_actual_1080p_multigop_stream(self):
        r=stitch(io.BytesIO(self.raw*2),self.root/'stream',frames=8,context={'scope':'libaom fixture only'},encode=self.encoder,pad=lambda x:x,timeout=30)
        self.assertEqual(r['keys'],[0,4]);self.assertTrue(r['dual_decoder_exact']);self.assertFalse(r['product_qualified']);self.assertEqual(r['recon_sha256'],hashlib.sha256(self.raw*2).hexdigest())
        print('WIDE_FIXTURE_IVF',r['ivf_sha256'],'RECON',r['recon_sha256'])
    def test_missing_native_proof_and_source(self):
        def bad(raw,n):
            a,b,c,d=self.encoder(raw,n);c['frames'][1]['recon_sha256']='0'*64;return a,b,c,d
        with self.assertRaisesRegex(ValueError,'native ledger identity'):stitch(io.BytesIO(self.raw*2),self.root/'bad',frames=8,context={},encode=bad,pad=lambda x:x)
        self.assertFalse((self.root/'bad'/'selected.ivf').exists())
        with self.assertRaisesRegex(ValueError,'source extent'):stitch(io.BytesIO(b'x'),self.root/'short',frames=8,context={},encode=self.encoder,pad=lambda x:x)
    def test_gpu_evidence_and_unapproved_tuning(self):
        with self.assertRaisesRegex(ValueError,'GPU evidence'):stitch(io.BytesIO(self.raw*2),self.root/'gpu',frames=8,context={},encode=self.encoder,pad=lambda x:x,gpu=True)
        with self.assertRaisesRegex(ValueError,'manifest drift'):calibration({},'holdout',8)

if __name__=='__main__':unittest.main()
