"""Local CPU regression for the full-clip pipeline; no formal benchmark authority."""
import json
from fractions import Fraction
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from full_clip_pipeline import execute
from streaming_dual_decode import digest


class FullClipTest(unittest.TestCase):
    def test_four_arms_offset_source(self):
        ff, fp = (str(Path(shutil.which(n)).resolve()) for n in ('ffmpeg', 'ffprobe'))
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            src = p/'source.nut'
            subprocess.run([ff, '-nostdin', '-v', 'error', '-xerror', '-n', '-f', 'lavfi', '-i',
                            'testsrc2=size=128x128:rate=30', '-frames:v', '24', '-vf', 'setpts=PTS+2',
                            '-c:v', 'ffv1', '-pix_fmt', 'yuv420p', '-fps_mode', 'passthrough', str(src)], check=True, timeout=30)
            meta = json.loads(subprocess.check_output([fp, '-v', 'error', '-select_streams', 'v:0',
                         '-show_entries', 'stream=width,height,avg_frame_rate,time_base,start_pts',
                         '-of', 'json', str(src)], timeout=30))['streams'][0]
            start = int(meta['start_pts'])*Fraction(meta['time_base'])
            self.assertEqual(start, Fraction(1, 15))
            ledger = p/'source.framehash'
            subprocess.run([ff, '-nostdin', '-v', 'error', '-xerror', '-n', '-copyts', '-threads', '2',
                            '-i', str(src), '-map', '0:v:0', '-an', '-pix_fmt', 'yuv420p', '-fps_mode',
                            'passthrough', '-enc_time_base', 'demux', '-f', 'framehash', '-hash', 'sha256',
                            str(ledger)], check=True, timeout=30)
            sr = p/'receipt.json'
            receipt = dict(source_sha256=digest(src), frames=24, meta=meta, first_pts_seconds=str(start),
                           normalized_hash_manifest_sha256=digest(ledger))
            sr.write_text(json.dumps(receipt))  # deliberately historical shape: no redundant source_timebase
            kwargs = dict(frames=24, fps=30, width=128, height=128, gop=12, threads=2, crf=36, timeout=30,
                          source_sha256=digest(src), ffmpeg_sha256=digest(ff), ffprobe_sha256=digest(fp))
            for arm in ('svt-p10', 'svt-p12', 'aom-good8', 'aom-rt8'):
                with self.subTest(arm=arm):
                    result = execute(ff, fp, src, sr, p/arm, arm=arm, **kwargs)
                    self.assertEqual(result['packet_count'], 24)
                    self.assertEqual(result['keyframe_indices'], [0, 12])
                    self.assertTrue(result['dual_decoder_exact'])
                    self.assertFalse(result['formal_authority'])
                    self.assertGreater(result['payload_bytes'], 0)
                    self.assertGreater(result['ssim'], 0)
                    print(arm, result['psnr_db'], result['ssim'], flush=True)
                    if arm.startswith('svt'):
                        log = (p/arm/'encode.log').read_text()
                        for line in log.splitlines():
                            if 'Preset M' in line or 'preset / tune / pred struct' in line:
                                print(line, flush=True)
            receipt['first_pts_seconds'] = '0'
            sr.write_text(json.dumps(receipt))
            with self.assertRaisesRegex(ValueError, 'source ledger identity'):
                execute(ff, fp, src, sr, p/'bad', arm='aom-rt8', **kwargs)
            self.assertFalse((p/'bad').exists())


if __name__ == '__main__':
    unittest.main()
