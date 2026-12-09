import pathlib
import shutil
import subprocess
import tempfile
import unittest
from benchmark_core import commands, measure_point, sha256, validate_split


class TestContract(unittest.TestCase):
    def test_splits(self):
        def entry(i):
            return {'family':str(i), 'source_sha256':f'{i:064x}', 'normalized_sha256':f'{i+8:064x}'}
        a, b = [entry(1), entry(2)], [entry(3), entry(4)]
        validate_split(a,b)
        for bad in ([a[0],b[1]], [dict(b[0],normalized_sha256=a[0]['normalized_sha256']),b[1]], [dict(b[0],path='/hidden'),b[1]], [b[0]], [dict(b[0],source_sha256='fake'),b[1]]):
            with self.assertRaises(ValueError):validate_split(a,bad)

    def test_commands(self):
        for arm in ('svt-p10','svt-p12','aom-good8','aom-rt8'):
            _, _, cmd = commands('ffmpeg','in','out',1920,1080,120,30,60,16,arm,36)
            self.assertEqual(cmd[cmd.index('-g')+1],'60')
            self.assertIn('-xerror',cmd)
        for arm in ('bad','x264'):
            with self.assertRaises(ValueError):commands('ffmpeg','in','out',64,64,12,30,12,2,arm,36)
        with self.assertRaises(ValueError):commands('ffmpeg','in','out',64,64,361,30,12,2,'svt-p12',36)

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'fixture tools missing')
    def test_real_cpu_fixture(self):
        ff, fp = shutil.which('ffmpeg'), shutil.which('ffprobe')
        with tempfile.TemporaryDirectory() as t:
            root=pathlib.Path(t); src=root/'fixture.yuv'
            subprocess.run([ff,'-nostdin','-v','error','-f','lavfi','-i','testsrc2=size=128x128:rate=12','-frames:v','12','-pix_fmt','yuv420p','-f','rawvideo',str(src)],check=True,timeout=30)
            opts=dict(source_sha=sha256(src),ffmpeg_sha=sha256(ff),ffprobe_sha=sha256(fp),w=128,h=128,frames=12,fps=12,gop=12,threads=2,crf=40,timeout=60)
            for arm in ('aom-good8','svt-p12'):
                r=measure_point(ff,fp,src,root/arm,arm=arm,**opts)
                self.assertTrue(r['dual_decoder_exact']);self.assertEqual(r['frames'],12);self.assertGreater(r['ivf_bytes'],32)
                self.assertTrue((root/arm/'receipt.json').is_file())
                self.assertFalse((root/arm/'libdav1d.yuv').exists())
                print('FIXTURE',arm,r['ivf_bytes'],r['psnr_db'],r['ssim'])
            with self.assertRaises(ValueError):measure_point(ff,fp,src,root/'bad',arm='aom-good8',**dict(opts,source_sha='0'*64))
            self.assertFalse((root/'bad').exists())

if __name__=='__main__':unittest.main()
