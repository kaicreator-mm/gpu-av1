import os,unittest
from pathlib import Path
from expanded_session_cost import reserve,calibrate
from expanded_dual import read_exact,BASE_REPORT
from stream_output import digest_file
class Cost(unittest.TestCase):
    def test_actual_single_reserve(self):
        path=Path(os.environ['D01_DUAL_BASE'])
        r,_=read_exact(path,BASE_REPORT)
        self.assertEqual(reserve(r['context']['wall_ns'],25),683986588105)
        for t,p in ((0,25),(900_000_000_000,25),(True,25),(100,-1),(100,101)):
            with self.assertRaises(ValueError):reserve(t,p)
    @unittest.skipUnless(os.environ.get('D01_DUAL_COMPLETE'),'actual dual terminal evidence not available')
    def test_actual_dual(self):
        root=Path(os.environ['D01_DUAL_COMPLETE'])
        x=calibrate(Path(os.environ['D01_EXPANDED_NATIVE_MANIFEST']),Path(os.environ['D01_DUAL_BASE']),root,report_pin=digest_file(root/'encoded/report.json'),resource_pin=digest_file(root/'encode.resource.json'))
        self.assertEqual(x['workload'],'replicated240')
        self.assertEqual(x['frames'],240);self.assertEqual(x['sessions'],2)
        self.assertFalse(x['physical_admission']);self.assertFalse(x['formal_authority'])
        self.assertGreater(x['overlap_ns'],0)
        print(x,flush=True)
