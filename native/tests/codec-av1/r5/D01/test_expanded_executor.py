import copy,json,os,unittest
from pathlib import Path
from expanded_executor import validate,preflight,run
from gpu_av1_cli import read_config
from stream_output import digest_file
class ExpandedCLI(unittest.TestCase):
    def test_actual_preflight_and_rejections(self):
        p=Path(os.environ['D01_EXPANDED_MANIFEST']);c=read_config(p,digest_file(p))
        self.assertEqual(preflight(c)[2],dict(lanes=[dict(cpu=0,route='rolling-motion')],placements=[0]))
        for key,value in (('frames',8),('qindex',32),('gop',8),('source_mode','demux'),('provenance','synthetic'),('gpu_sessions',2)):
            x=copy.deepcopy(c);x[key]=value
            with self.assertRaises(ValueError):validate(x)
        x=copy.deepcopy(c);x['expanded']['cubin']['sha256']='0'*64
        with self.assertRaises(ValueError):validate(x)
        with self.assertRaises(ValueError):run(c,Path('/nonexistent'),context={},authorize=lambda _:False)
    def test_real_compute_and_mutations(self):
        from expanded_executor import verify_compute,PREFIX_SOURCE,PINS
        from wide_reference import FRAME as PADDED
        p=Path(os.environ['D01_EXPANDED_SHORT_REPORT'])
        self.assertEqual(digest_file(p),'df0e0a12a843b9db0bd7d4e8c91fa8916a733c00b4a5899924bdaa0bd5b2a3ab')
        r=json.loads(p.read_text());x=r['context']
        self.assertTrue(r['dual_decoder_exact'])
        self.assertEqual(x['gpu']['source_upload_bytes'],8*PADDED)
        self.assertEqual(x['cubin_sha256'],PINS['cubin'])
        verify_compute(x,8,PREFIX_SOURCE)
        for path,value in (
            (('gpu','source_upload_bytes'),8*3110400),
            (('gpu','launches_saved'),0),
            (('gpu','resident_motion','motion','shared_source_frames'),0),
            (('gpu','resident_motion','epoch','active'),[8]),
            (('projection','fused_anchor','calls'),0),
            (('expanded_cost','library_sha256'),'0'*64),
            (('native_entropy','frames'),7),
            (('context_destroyed',),False),
            (('formal_authority',),True)):
            y=copy.deepcopy(x);z=y
            for k in path[:-1]:z=z[k]
            z[path[-1]]=value
            with self.assertRaises(ValueError):verify_compute(y,8,PREFIX_SOURCE)
    def test_short_manifest(self):
        p=Path(os.environ['D01_EXPANDED_SHORT_MANIFEST']);c=read_config(p,digest_file(p))
        self.assertEqual(c['frames'],8);self.assertEqual(preflight(c)[2]['placements'],[0])
    def test_native_manifest_and_real_receipt(self):
        from expanded_executor import verify_compute,verify_native,PREFIX_SOURCE
        p=Path(os.environ['D01_EXPANDED_NATIVE_MANIFEST']);c=read_config(p,digest_file(p))
        self.assertEqual(c['frames'],120);self.assertEqual(preflight(c)[2]['placements'],[0])
        for k in ('validator','cost_bridge'):
            x=copy.deepcopy(c);del x['expanded'][k]
            with self.assertRaises(ValueError):validate(x)
            x=copy.deepcopy(c);x['expanded'][k]['sha256']='0'*64
            with self.assertRaises(ValueError):validate(x)
        p=Path(os.environ['D01_EXPANDED_NATIVE_REPORT'])
        self.assertEqual(digest_file(p),'48ed12817019aa704287ee2a664e5860e2787b0fc05e67171625e6e617a437bf')
        r=json.loads(p.read_text());x=r['context'];verify_compute(x,8,PREFIX_SOURCE);verify_native(x,c['expanded'])
        for group,k,v in (('projection','validator_sha256','0'*64),('expanded_cost','bridge_sha256','0'*64),('expanded_cost','bridge_profiles',0)):
            y=copy.deepcopy(x);y[group][k]=v
            with self.assertRaises(ValueError):verify_native(y,c['expanded'])
        y=copy.deepcopy(c);del y['expanded']['validator'];del y['expanded']['cost_bridge']
        with self.assertRaises(ValueError):verify_native(x,y['expanded'])
