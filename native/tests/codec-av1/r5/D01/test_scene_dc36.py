import copy,json,unittest
from scene_dc36_windows import inventory,prefix,ROOT,ANCHOR_PIN
from expanded_scene import CUT8
from expanded_executor import verify_compute
from scene_fast_windows import window

class SceneDC36(unittest.TestCase):
    def test_full_reference(self):
        x=inventory()
        self.assertEqual(x['dc_windows'],[2])
        self.assertEqual(x['anchor_dc36_sha256'],ANCHOR_PIN)
        self.assertEqual([len(prefix(i)) for i in range(5)],[120,3,117,8,112])
    def test_legacy_and_gated_proof(self):
        p=ROOT/'scene-fast360/encoded/window-00002/encoded/report.json'
        s=window(2);x=json.loads(p.read_text())['context']
        verify_compute(x,117,s['segment_sha256'],scene_window=s)
        p=ROOT.parent/'d01-native-dc36-68da529/native-dc36-8/encoded/report.json'
        x=json.loads(p.read_text())['context']
        verify_compute(x,8,CUT8,native_dc36=True)
        with self.assertRaises(ValueError):verify_compute(x,8,CUT8)
        for field,value in (('dc36_skipped',0),('avoided_ac_projections',1),('library_sha256','0'*64)):
            y=copy.deepcopy(x);y['projection']['fused_anchor'][field]=value
            with self.assertRaises(ValueError):verify_compute(y,8,CUT8,native_dc36=True)
