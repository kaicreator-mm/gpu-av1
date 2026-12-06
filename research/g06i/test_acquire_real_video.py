"""Local integrity tests; no claim of external acquisition or real footage."""
import hashlib,json,tempfile,unittest
from pathlib import Path
from acquire_real_video import MANIFEST,verify,acquire
class Tests(unittest.TestCase):
    def test_manifest(self):
        m=json.loads(MANIFEST.read_text());self.assertEqual({e['role'] for e in m['sources']},{'development','holdout'});self.assertEqual(len({e['sha1'] for e in m['sources']}),2);self.assertTrue(all(e['license']=='CC0-1.0' and e['width']==1920 and e['height']==1080 and len(e['sha1'])==40 for e in m['sources']))
    def test_local_integrity(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'file';b=b'fixture';p.write_bytes(b);e=dict(bytes=len(b),sha1=hashlib.sha1(b).hexdigest());self.assertEqual(verify(p,e),hashlib.sha256(b).hexdigest());out=Path(d)/'fresh';self.assertEqual(acquire(e,out,local=p),(p,hashlib.sha256(b).hexdigest()));self.assertFalse(out.exists())
            for data in (b'fixtur',b'fixturE'):
                p.write_bytes(data)
                with self.assertRaises(ValueError):acquire(e,out,local=p)
                self.assertFalse(out.exists())
    def test_bounds(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'existing';p.write_bytes(b'x')
            with self.assertRaises(ValueError):acquire({},p)
            with self.assertRaises(ValueError):acquire({},Path(d)/'new',timeout=181)
if __name__=='__main__':unittest.main(verbosity=2)
