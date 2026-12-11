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
