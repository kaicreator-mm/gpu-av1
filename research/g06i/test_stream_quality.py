"""Replay actual stream artifacts with the pinned decoder, and reject corrupt accounting."""
import argparse,copy,json,sys,tempfile,unittest
from pathlib import Path
from stream_quality import audit_groups
from video_qualification import file_sha,run
HERE=Path(__file__).resolve().parent;ARCHIVE=HERE/'results/hw-r2-slice26-host'
class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();cls.rows={}
        for mode in ('fixed','feedback'):
            d=ARCHIVE/mode;r=json.loads((d/'report.json').read_text());q=json.loads((d/'quality.json').read_text());v=(d/'output.ivf').read_bytes();decoder=BIN/'aomdec';assert file_sha(decoder)==q['decoders']['aomdec']['sha256'];out=Path(cls.temp.name)/(mode+'.yuv');run([decoder,'--i420','--rawvideo','--threads=1','-o',out,d/'output.ivf']);y=out.read_bytes();assert file_sha(out)==q['recon_sha256'];rows=[json.loads(l) for l in (d/'groups.jsonl').read_text().splitlines()];cls.rows[mode]=(v,y,tuple(r['geometry']),r['frames'],rows,r,q)
    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()
    def test_actual_rates(self):
        for mode,data in self.rows.items():
            self.assertEqual(audit_groups(*data[:-1]),data[-1]['rate'])
        f,b=self.rows['fixed'][-1],self.rows['feedback'][-1];self.assertEqual([x['qindex'] for x in b['rate']['groups']],[128,144,160]);self.assertEqual([x['qindex'] for x in f['rate']['groups']],[128]*3);self.assertLess(b['rate']['feedback_bitrate_bps'],f['rate']['feedback_bitrate_bps']);self.assertAlmostEqual(b['feedback_error_pct'],38.975);self.assertFalse(b['rate_control_qualified'])
    def test_feedback_reject(self):
        v,y,g,n,rows,r,_=self.rows['feedback']
        for field,value in [('actual_bits',1),('debt_bits','0'),('next_qindex',128),('cumulative_frames',1)]:
            bad=copy.deepcopy(rows);bad[0]['rate_control'][field]=value
            with self.subTest(field=field),self.assertRaises(ValueError):audit_groups(v,y,g,n,bad,r)
    def test_scope_reject(self):
        v,y,g,n,rows,r,_=self.rows['feedback']
        for field,value in [('first',1),('frames',2),('qindex',160),('ivf_sha256','0'*64),('recon_sha256','0'*64)]:
            bad=copy.deepcopy(rows);bad[0][field]=value
            with self.subTest(field=field),self.assertRaises(ValueError):audit_groups(v,y,g,n,bad,r)
        with self.assertRaises(ValueError):audit_groups(v,y,g,n,rows[:-1],r)
    def test_no_fabricated_feedback(self):
        v,y,g,n,rows,r,_=self.rows['fixed'];bad=copy.deepcopy(rows);bad[0]['rate_control']={}
        with self.assertRaises(ValueError):audit_groups(v,y,g,n,bad,r)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--bin-dir',type=Path,required=True);a=p.parse_args();BIN=a.bin_dir;unittest.main(argv=[sys.argv[0]],verbosity=2)
