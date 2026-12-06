"""I01 matched plan tests consume actual historical physical receipts."""
import copy,json,unittest
from integration_hw_r2 import CANDIDATES,build_plan,integration_gate
from integration_cost_evidence import load
from physical_hw_r2 import FLAGS,DAG,gate

class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.index=load();cls.dag=json.loads(DAG.read_text())
    def test_common_baseline(self):
        for c in CANDIDATES:
            q=build_plan(c,'abba',self.index);gate(q,self.dag);self.assertEqual([x['arm'] for x in q['runs']],['reference','candidate','candidate','reference']);self.assertEqual(q['runs'][0]['flags'],FLAGS);self.assertEqual(q['runs'][0],q['runs'][3]);self.assertEqual(q['runs'][1],q['runs'][2]);self.assertFalse(q['promotion'])
            historical=next(r for r in self.index['observations'] if r['case']==CANDIDATES[c][0] and r['phase']=='abba');self.assertEqual(q['runs'][1]['flags'],historical['flags']['candidate']);self.assertEqual(q['nomination']['artifact_sha256'],historical['artifact_sha256'])
    def test_stage_separation(self):
        for c in CANDIDATES:
            if c.endswith('serial'):
                with self.assertRaises(ValueError):build_plan(c,'stages',self.index)
            else:
                q=build_plan(c,'stages',self.index);self.assertEqual(len(q['runs']),2);self.assertTrue(all(x['flags']['GPU_AV1_PROFILE_STAGES']=='1' for x in q['runs']))
    def test_evidence_reject(self):
        for key,value in [('observation','overlap_or_tie'),('eligible_for_default',True),('workload',{})]:
            r=copy.deepcopy(self.index);x=next(y for y in r['observations'] if y['case']=='a05-combined' and y['phase']=='abba');x[key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):build_plan('i01-wiener-combined','abba',r)
        with self.assertRaises(ValueError):build_plan('i01-wiener-combined','abba',self.index,1024)
    def test_gates(self):
        integration_gate(self.dag)
        for name in ('A01','A02','A03','A04','A05'):
            d=copy.deepcopy(self.dag);next(x for x in d['tasks'] if x['id']==name)['status']='pending'
            with self.subTest(task=name),self.assertRaises(ValueError):integration_gate(d)
if __name__=='__main__':unittest.main(verbosity=2)
