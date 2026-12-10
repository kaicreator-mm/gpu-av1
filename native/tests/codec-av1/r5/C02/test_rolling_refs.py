import unittest
from rolling_refs import RollingReferences,selected_header
F=368640
class RollingTest(unittest.TestCase):
    def test_order_and_reset(self):
        c=RollingReferences(max_gop=4);a=bytes(F);b=bytes([2])*F
        p=c.begin(0,a,None);self.assertTrue(p.key);c.publish_selected(p,a)
        for i in (1,2,3):
            p=c.begin(i,b,a,diagnostic_oldest=True);self.assertEqual(p.selected_index,0)
            self.assertEqual(c.get(i,c.generation),a)
            c.publish_selected(p,b)
        p=c.begin(4,b,b);self.assertTrue(p.key);c.publish_selected(p,b)
        self.assertEqual(c.generation,2);self.assertEqual({s[0] for s in c.slots},{4})
    def test_actual_slot_header(self):
        c=RollingReferences();a=bytes(F);b=bytes([2])*F
        p=c.begin(0,a,None);c.publish_selected(p,a)
        p=c.begin(1,b,a);c.publish_selected(p,b)
        p=c.begin(2,a,b);self.assertNotEqual(p.selected_slot,0)
        _,fields=selected_header(p,208,(0,0,0,0,0),None,None)
        m={r["name"]:r["value"] for r in fields}
        self.assertEqual(m["ref_frame_idx[0]"],p.selected_slot);self.assertEqual(m["refresh_frame_flags"],1<<p.refresh_slot)
    def test_stale_publication(self):
        c=RollingReferences();a=bytes(F)
        p=c.begin(0,a,None);c.publish_selected(p,a);q=c.begin(1,a,a)
        with self.assertRaises(ValueError):c.publish_selected(p,a)
        self.assertTrue(c.failed);self.assertEqual(c.next_index,1)
        with self.assertRaises(ValueError):c.publish_selected(q,a)
    def test_abort_and_no_partial(self):
        c=RollingReferences();a=bytes(F)
        p=c.begin(0,a,None);c.publish_selected(p,a);q=c.begin(1,a,a)
        c.abort()
        with self.assertRaises(ValueError):c.publish_selected(q,a)
        self.assertEqual(c.next_index,1)
    def test_explicit_and_lookahead_cut(self):
        c=RollingReferences();a=bytes(F);b=bytes([255])*F
        p=c.begin(0,a,None);c.publish_selected(p,a)
        p=c.begin(1,b,a,b);self.assertEqual(p.reason,"lookahead-cut");c.publish_selected(p,b)
        p=c.begin(2,b,b,b,cut=True);self.assertEqual(p.reason,"explicit-cut")
if __name__=="__main__":unittest.main()
