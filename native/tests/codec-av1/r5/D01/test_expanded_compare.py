import os,unittest,shutil,tempfile
from pathlib import Path
from expanded_compare import compare,read_completed
from stream_output import digest_file
class Compare(unittest.TestCase):
    def test_real_short_and_full(self):
        a=Path(os.environ['D01_COMPARE_BASE']);b=Path(os.environ['D01_COMPARE_NEW']);full=Path(os.environ['D01_COMPARE_FULL'])
        ap='df0e0a12a843b9db0bd7d4e8c91fa8916a733c00b4a5899924bdaa0bd5b2a3ab'
        bp='48ed12817019aa704287ee2a664e5860e2787b0fc05e67171625e6e617a437bf'
        fp='8b6300541a7ef2e337e2e39573e4ca5e1c35d43243972a04cc5dfca4cd54cd86'
        r=compare(a,b,ap,bp);self.assertEqual(r['packet_recon_exact'],8)
        _,rows,total=read_completed(full,fp);self.assertEqual((len(rows),total),(120,420191))
        with self.assertRaises(ValueError):compare(a,full,ap,fp)
        with tempfile.TemporaryDirectory() as td:
            d=Path(td)
            for name in ('report.json','frames.jsonl','selected.ivf'):shutil.copyfile(b/name,d/name)
            with (d/'selected.ivf').open('ab') as f:f.write(b'x')
            with self.assertRaises(ValueError):read_completed(d,bp)
            shutil.copyfile(b/'selected.ivf',d/'selected.ivf')
            with (d/'frames.jsonl').open('ab') as f:f.write(b'\n')
            with self.assertRaises(ValueError):read_completed(d,bp)
