import hashlib,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from wide_pair import prefix_digest,pin_files,compare_pair
from wide_gop import FRAME
from stream_output import digest_file

class PairTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve()
    def test_prefix_exact_and_short(self):
        p=self.root/'source';p.write_bytes(bytes(9*FRAME));self.assertEqual(prefix_digest(p,8),hashlib.sha256(bytes(8*FRAME)).hexdigest());p.write_bytes(b'x')
        with self.assertRaisesRegex(ValueError,'prefix extent'):prefix_digest(p,8)
    def test_asset_drift_before_execution(self):
        pins={}
        for n in ('native','motion','cubin','ffmpeg','ffprobe'):
            p=self.root/n;p.write_bytes(n.encode());pins[n]=dict(path=str(p),sha256=digest_file(p))
        with patch('wide_pair.shutil.which',side_effect=lambda n:str(self.root/n)):
            self.assertEqual(len(pin_files(pins)),5);(self.root/'native').write_bytes(b'drift')
            with self.assertRaisesRegex(ValueError,'asset drift'):pin_files(pins)
    def attempt(self,route):
        root=self.root/route;root.mkdir();(root/'selected.ivf').write_bytes(b'fixture');rows=[]
        for g in range(2):
            p=root/f'gop-{g:03d}.json';p.write_text(json.dumps(dict(gop=g,first=4*g,frames=4,ledger=dict(frames=[{}]*4),metrics=dict(device=dict(context_destroyed=True,cleanup_errors=[],ac=5) if route=='legacy-wide-gpu' else None))))
            for j in range(4):rows.append(dict(index=4*g+j,key=j==0,packet_sha256='a'*64,recon_sha256='b'*64,bits=8,evidence=dict(gop=g,local_index=j,gop_receipt_sha256=digest_file(p))))
        (root/'frames.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in rows));c=dict(route=route,gop_sizes=[4,4],calibration={'family':'test'},expected_prefix_sha256='c'*64,source_prefix_sha256='c'*64,assets={},qindex=208,profile='baseline',wall_ns=100)
        (root/'report.json').write_text(json.dumps(dict(frames=8,keys=[0,4],dual_decoder_exact=True,product_qualified=False,ivf_sha256=digest_file(root/'selected.ivf'),ledger_sha256=digest_file(root/'frames.jsonl'),recon_sha256='d'*64,context=c)))
        return root
    def test_pair_parity_and_receipt_drift(self):
        a=self.attempt('legacy-wide-cpu');b=self.attempt('legacy-wide-gpu');r=compare_pair(a,b);self.assertEqual(r['gpu_ac'],10);self.assertFalse(r['rolling_graph']);self.assertFalse(r['formal_authority'])
        p=b/'gop-001.json';p.write_text(p.read_text()+' ')
        with self.assertRaisesRegex(ValueError,'journal binding'):compare_pair(a,b)
if __name__=='__main__':unittest.main()
