"""Receipt consumer regression on actual archived Wiener physical output."""
import copy,json,unittest
from pathlib import Path
from physical_filter_receipt import ARCHIVE,validate_report,selftest

class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.archive=json.loads(ARCHIVE.read_text())
        cls.report=json.loads((Path(__file__).parent/'results/hw-r2-slice22-physical/wiener-abba/report.json').read_text())
    def test_archive(self):self.assertEqual(selftest(self.archive)['host_archive_checks'],21)
    def test_physical(self):
        r=validate_report(self.report,self.archive)
        self.assertTrue(r['invariant_counter_parity']);self.assertTrue(r['physical_scratch_budget_checked'])
        self.assertEqual(r['runs'][1]['filters']['scratch'],15802368)
    def test_reject(self):
        for field,value in [('scratch',0),('scratch',2**28),('upload_bytes',1),('stage_waits',0),('publication_pending',True)]:
            r=copy.deepcopy(self.report);r['runs'][1]['metrics']['device']['loop_filters'][field]=value
            with self.subTest(field=field,value=value),self.assertRaises(ValueError):validate_report(r,self.archive)
        for field,value in [('device_plus_scratch',1),('scratch_bytes',1),('context_destroyed',False)]:
            r=copy.deepcopy(self.report);r['runs'][1]['metrics']['device'][field]=value
            with self.subTest(field=field),self.assertRaises(ValueError):validate_report(r,self.archive)
        r=copy.deepcopy(self.report);r['physical_cuda']=False
        with self.assertRaises(ValueError):validate_report(r,self.archive)
if __name__=='__main__':unittest.main(verbosity=2)
