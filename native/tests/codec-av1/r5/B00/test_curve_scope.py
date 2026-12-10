import copy
import itertools
import unittest
from curve_scope import audit, effective_preset, ARMS, CRFS


def summary():
    rows=[]
    for f,a,c in itertools.product(('a','b','c'),ARMS,CRFS):
        q=50-c/4+(10 if a=='aom-good8' else 0)
        vals=dict(psnr_db=q,payload_bps=10000-c*100,fps=10,ssim=.9)
        rows.append(dict(family=f,arm=a,crf=c,replicates=3,metrics={k:dict(minimum=v,median=v,maximum=v) for k,v in vals.items()}))
    return dict(status='DIAGNOSTIC_AGGREGATION_ONLY',anchor_selected=False,product_qualified=False,independent_families=3,points=rows)


class ScopeTests(unittest.TestCase):
    def test_domains(self):
        r=audit(summary());self.assertEqual(len(r['curves']),12);self.assertEqual(len(r['comparisons']),18)
        self.assertTrue(all(x['strict_monotonic'] for x in r['curves']))
        self.assertEqual(sum(x['positive_overlap'] for x in r['comparisons']),9);self.assertFalse(r['anchor_selected'])
    def test_missing_and_duplicate(self):
        s=summary();s['points'][-1]=s['points'][0]
        with self.assertRaisesRegex(ValueError,'coverage'):audit(s)
    def test_plateau_and_bad_metrics(self):
        s=summary();s['points'][1]['metrics']['psnr_db']=s['points'][0]['metrics']['psnr_db'].copy()
        r=audit(s);self.assertFalse(r['curves'][0]['strict_monotonic'])
        s['points'][0]['metrics']['fps']['median']=float('nan')
        with self.assertRaisesRegex(ValueError,'metric domain'):audit(s)
    def test_effective_preset(self):
        p='SVT [config]: preset / tune / pred struct : 11 / PSNR / random access'
        self.assertEqual(effective_preset('svt-p12','Preset M12 is mapped to M11.\n'+p),11)
        with self.assertRaisesRegex(ValueError,'remapping'):effective_preset('svt-p12',p)
        with self.assertRaisesRegex(ValueError,'unexpected'):effective_preset('svt-p10',p)
        self.assertEqual(effective_preset('svt-p10',p.replace('11','10')),10)
if __name__=='__main__':unittest.main()
