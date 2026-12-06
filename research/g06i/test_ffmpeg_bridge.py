"""Actual archived real stream and bounded adapter failure semantics."""
import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from ffmpeg_bridge import transcode
from video_qualification import file_sha
HERE=Path(__file__).resolve().parent
ARCH=HERE/'results/hw-r2-slice33-bridge';SRC=HERE/'results/hw-r2-slice31-real/source.mp4'
class Tests(unittest.TestCase):
    def test_actual_archive(self):
        r=json.loads((ARCH/'report.json').read_text());old=json.loads((HERE/'results/hw-r2-slice31-real/cpu/quality.json').read_text());self.assertTrue(r['decoded_exact'] and r['quality']['dual_decoder_exact']);self.assertEqual(r['quality']['ivf_sha256'],old['ivf_sha256']);self.assertEqual(r['quality']['recon_sha256'],old['recon_sha256']);self.assertEqual(r['mp4_sha256'],file_sha(ARCH/'output.mp4'));self.assertFalse(r['requested_gpu']);self.assertFalse(r['promotion']);self.assertEqual(r['input']['source_sha256'],file_sha(SRC));self.assertEqual(r['probe'],dict(codec_name='av1',width=640,height=384,avg_frame_rate='30/1',nb_frames='8'))
        for f,h in r['artifacts'].items():self.assertEqual(file_sha(ARCH/f),h)
    def args(self,d):
        out=Path(d)/'out';b=Path(d)/'decoder';b.write_bytes(b'fixture');dec=[(n,b,file_sha(b)) for n in ('aomdec','dav1d')];return [SRC,file_sha(SRC),out,(640,384),8,176,3,dec]
    def test_scope_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            args=self.args(d)
            for i,v in ((3,(1920,1088)),(4,9),(5,129),(6,2),(7,[])):
                a=args.copy();a[i]=v
                with self.subTest(i=i),self.assertRaises(ValueError):transcode(*a,resize=True)
                self.assertFalse(args[2].exists())
    def test_existing_destination(self):
        with tempfile.TemporaryDirectory() as d:
            a=self.args(d);a[2].mkdir();(a[2]/'keep').write_text('keep')
            with self.assertRaises(ValueError):transcode(*a,resize=True)
            self.assertEqual((a[2]/'keep').read_text(),'keep')
    def test_source_hash_failure(self):
        with tempfile.TemporaryDirectory() as d:
            a=self.args(d);a[1]='0'*64
            with patch('ffmpeg_bridge.os.sched_getaffinity',return_value={0}),self.assertRaises(ValueError):transcode(*a,resize=True)
            self.assertFalse(a[2].exists());self.assertEqual(list(Path(d).glob('.gpu-av1-bridge-*')),[])
    def test_encoder_failure_cleanup(self):
        with tempfile.TemporaryDirectory() as d:
            a=self.args(d)
            with patch('ffmpeg_bridge.os.sched_getaffinity',return_value={0}),patch('ffmpeg_bridge.prepare',return_value={}),patch('ffmpeg_bridge.subprocess.run',side_effect=RuntimeError('encoder failed')),self.assertRaisesRegex(RuntimeError,'encoder failed'):transcode(*a,resize=True)
            self.assertFalse(a[2].exists());self.assertEqual(list(Path(d).glob('.gpu-av1-bridge-*')),[])
if __name__=='__main__':unittest.main(verbosity=2)
