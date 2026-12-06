"""Selection replays actual measured evidence; no GPU or fabricated qualification."""
import copy,unittest
from integration_selection import select,SOURCE,CUBIN,INPUT,CAP,FLAGS
from integration_cost_evidence import load
class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.index=load()
    def choose(self,kind='plain',budget=CAP,index=None,source=SOURCE,cubin=CUBIN,raw=INPUT):return select(self.index if index is None else index,kind,raw,source,cubin,budget)
    def test_plain(self):
        r=self.choose();self.assertEqual(r['selected'],'i01-plain-child');self.assertEqual(len(r['candidates']),2);self.assertFalse(r['promotion']);self.assertEqual(r['selected_flags']['GPU_AV1_EXPERIMENTAL_CHILD_WAVES'],'1');self.assertGreater(r['candidates'][0]['conservative_observed_reduction_pct'],0)
    def test_budget(self):
        r=self.choose(budget=200000);self.assertEqual(r['selected'],'i01-plain-serial');self.assertEqual(r['rejected'][0]['reason'],'measured_bound_exceeds_budget');r=self.choose(budget=100000);self.assertIsNone(r['selected']);self.assertEqual(r['selected_flags'],FLAGS)
    def test_unmeasured(self):
        for kwargs in (dict(raw='0'*64),dict(source=dict(head='0'*40)),dict(cubin='0'*64),dict(kind='unknown')):
            r=self.choose(**kwargs);self.assertIsNone(r['selected']);self.assertEqual(r['reason'],'unmeasured_scope_reference');self.assertFalse(r['promotion'])
    def test_missing_or_overlap(self):
        d=copy.deepcopy(self.index);d['observations']=[x for x in d['observations'] if not(x['case']=='i01-plain-child' and x['phase']=='stages')];r=self.choose(index=d);self.assertEqual(r['selected'],'i01-plain-serial');self.assertEqual(r['rejected'][0]['reason'],'missing_stage_pair')
        for x in d['observations']:
            if x['case']=='i01-plain-serial':x['samples']['candidate'][0]['wall_ms']=10000
        self.assertIsNone(self.choose(index=d)['selected'])
    def test_filter_scope(self):
        for kind,case in [('wiener','i01-wiener-combined'),('sgr','i01-sgr-chain')]:
            r=self.choose(kind=kind);self.assertEqual(r['selected'],case);self.assertEqual(r['candidates'][0]['bound_bytes'],17392748);self.assertFalse(r['execution_admitted']);self.assertIsNone(self.choose(kind=kind,budget=1048576)['selected'])
    def test_mismatch(self):
        for field,value in [('source',{}),('flags',dict(reference={},candidate=FLAGS)),('output',dict(input_sha256='0'*64))]:
            d=copy.deepcopy(self.index);next(x for x in d['observations'] if x['case']=='i01-plain-child' and x['phase']=='abba')[field]=value
            with self.subTest(field=field),self.assertRaises(ValueError):self.choose(index=d)
if __name__=='__main__':unittest.main(verbosity=2)
