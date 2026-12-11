import unittest
from wide_quantizer import context, supported, check_scope, assets, GRID, frame_headers
class QuantizerContextTests(unittest.TestCase):
    def test_contexts(self):
        self.assertEqual([context(q) for q in GRID],[0,1,1,2,2,3,3,3,3,3,3,3])
        self.assertTrue(all(supported(q) for q in GRID))
        self.assertFalse(supported(True))
        self.assertEqual(set(assets()['contexts']),{'0','1','2','3'})
    def test_scope(self):
        for k,v in [('frontier',True),('graph_pins',{}),('filter_pin',{}),('gpu_filters',True)]:
            with self.assertRaisesRegex(ValueError,'plain rolling'):check_scope(80,**{k:v})
        check_scope(208,frontier=True)
    def test_header_rewrite(self):
        import encode_cli
        import wire
        from rolling_refs import selected_header
        p,_=frame_headers(wire,selected_header,80)
        a,fields=p.header(80,(0,0,0,0,0),None,None,False)
        _,old=wire.header(128)
        self.assertEqual([r['value'] for r in fields if r['name']=='base_q_idx'],[80])
        self.assertEqual([r for r in fields if r['name']!='base_q_idx'],[r for r in old if r['name']!='base_q_idx'])
        self.assertTrue(a)
if __name__=='__main__':unittest.main()
