"""I01 index tests use real archived receipts; no new physical execution."""
import copy,json,tempfile,unittest,shutil
from pathlib import Path
from integration_cost_evidence import RESULTS,load,comparison,digest

class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index=load();cls.parent=json.loads((RESULTS/'hw-r2-slice22.json').read_text());cls.path='hw-r2-slice22-physical/wiener-abba/report.json';cls.raw=(RESULTS/cls.path).read_bytes();cls.report=json.loads(cls.raw)
    def test_actual_inventory(self):
        r=self.index;self.assertEqual(len(r['observations']),36);self.assertEqual(sum(x['phase']=='abba' for x in r['observations']),21);self.assertEqual(sum(x['phase']=='stages' for x in r['observations']),15);self.assertEqual(r['new_physical_runs'],0);self.assertFalse(r['physical_acceptance']);self.assertTrue(all(not x['eligible_for_default'] for x in r['observations']));self.assertNotIn('a05-combined ABBA/stages',r['missing']);self.assertNotIn('a01-projection physical ABBA/stages',r['missing']);self.assertNotIn('I01 Wiener/SGR integrated ABBA/stages',r['missing'])
    def test_workload_separation(self):
        rows={x['case']+':'+x['phase']:x for x in self.index['observations']}
        self.assertEqual(rows['s09-serial:abba']['observation'],'candidate_samples_faster');self.assertEqual(rows['s09-resident:abba']['observation'],'reference_samples_faster');self.assertEqual(rows['a02-small:abba']['observation'],'overlap_or_tie');self.assertAlmostEqual(rows['a04-wiener:abba']['wall_reduction_pct'],2.7858,places=3);self.assertIsNone(rows['a04-wiener:stages']['wall_reduction_pct']);self.assertNotEqual(rows['a04-wiener:abba']['workload'],rows['batch32-warp:abba']['workload'])
    def test_reject_mutations(self):
        for name,change in [('nonphysical',lambda r:r.update(physical_cuda=False)),('bad decoder',lambda r:r.update(dual_decoder_exact=False)),('wrong source',lambda r:r['source'].update(head='0'*40)),('wrong cubin',lambda r:r.update(cubin_sha256='0'*64)),('wrong order',lambda r:r['runs'][0].update(arm='candidate')),('flags',lambda r:r['runs'][1]['flags'].update(GPU_AV1_CPU_WORKERS='8')),('fake wall',lambda r:r['runs'][1]['metrics'].update(wall_ms=1)),('resource',lambda r:r['runs'][1]['metrics']['device'].update(device_plus_scratch=2**28)),('cleanup',lambda r:r['runs'][1]['metrics']['device'].update(context_destroyed=False)),('promoted',lambda r:r.update(promotion=True))]:
            r=copy.deepcopy(self.report);change(r)
            with self.subTest(name=name),self.assertRaises(ValueError):comparison(r,self.parent,self.path,digest(self.raw))
    def test_manifest_tamper(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);shutil.copy(RESULTS/'hw-r2-slice16.json',root);shutil.copytree(RESULTS/'hw-r2-slice16-physical',root/'hw-r2-slice16-physical');p=root/'hw-r2-slice16-physical/root-abba.json';p.write_bytes(p.read_bytes()+b' ')
            with self.assertRaisesRegex(ValueError,'artifact SHA256'):load(root)
    def test_missing_case(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);shutil.copytree(RESULTS/'hw-r2-slice16-physical',root/'hw-r2-slice16-physical');p=root/'hw-r2-slice16.json';r=json.loads((RESULTS/p.name).read_text());del r['artifacts']['root-abba.json'];p.write_text(json.dumps(r))
            with self.assertRaisesRegex(ValueError,'completeness'):load(root)
if __name__=='__main__':unittest.main(verbosity=2)
