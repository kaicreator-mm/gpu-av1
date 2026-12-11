import os,unittest
from pathlib import Path
from stream_output import digest_file
from observed_session_cost import calibrate
class Calibration(unittest.TestCase):
    def test_actual_pinned_triple(self):
        root=Path(os.environ['D01_TRIPLE_ROOT'])
        def pin(p):
            p=p.resolve();return dict(path=str(p),sha256=digest_file(p))
        m=pin(root/'q208-triple360.json')
        r=pin(root/'.gpu-av1-stage-wmy_5gwc/encode/report.json')
        z=pin(root/'.gpu-av1-stage-wmy_5gwc/encode.resource.json')
        cost,e=calibrate(m,r,z,reserve_percent=25)
        self.assertEqual(e['sessions'],3)
        self.assertEqual(e['worker_ns'],[386723057183,426331755416,386067994957])
        self.assertEqual(e['conservative_cost_ns'],532914694270)
        self.assertTrue(all(l['cost_ns']==[532914694270] for l in cost['lanes']))
        with self.assertRaises(ValueError):calibrate(dict(m,sha256='0'*64),r,z)
        with self.assertRaises(ValueError):calibrate(m,r,z,reserve_percent=101)
