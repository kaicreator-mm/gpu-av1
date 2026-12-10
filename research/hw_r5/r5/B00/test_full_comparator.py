import pathlib,shutil,subprocess,tempfile,unittest,json
from source_admission import verify_source,pin_tools
from full_comparator import measure_full

class TestFull(unittest.TestCase):
    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"tools missing")
    def test_offset_streaming(self):
        ff=shutil.which("ffmpeg");fp=shutil.which("ffprobe")
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td);src=root/"source.mp4"
            subprocess.run([ff,"-nostdin","-v","error","-f","lavfi","-i","testsrc2=size=128x128:rate=30","-frames:v","12","-vf","setpts=PTS+2","-c:v","libx264","-threads","1","-pix_fmt","yuv420p",str(src)],check=True,timeout=30)
            proof=root/"proof";verify_source(ff,fp,src,proof,w=128,h=128,fps=30,frames=12,threads=1)
            pins=root/"pins.json";pins.write_text(json.dumps(pin_tools(ff,fp)))
            for arm in ("aom-good8","svt-p12"):
                r=measure_full(ff,fp,src,proof/"receipt.json",pins,root/arm,arm=arm,crf=40,gop=6,threads=2,timeout=60)
                self.assertEqual(r["keyframe_indices"],[0,6]);self.assertTrue(r["fixed_gop_verified"]);self.assertEqual(r["packet_count"],12);self.assertTrue(r["dual_decoder_exact"]);self.assertEqual(r["payload_bytes"]+r["container_bytes"],r["ivf_bytes"])
                print("FULL_FIXTURE",arm,r["payload_bytes"],r["psnr_db"],r["ssim"])
                self.assertFalse(list((root/arm).glob("*.yuv")))
            bad=json.loads(pins.read_text());bad[next(iter(bad))]["sha256"]="0"*64;pins.write_text(json.dumps(bad))
            with self.assertRaises(ValueError):measure_full(ff,fp,src,proof/"receipt.json",pins,root/"bad",arm="aom-good8",crf=40,gop=6,threads=2,timeout=60)
            self.assertFalse((root/"bad").exists())
if __name__=="__main__":unittest.main()
