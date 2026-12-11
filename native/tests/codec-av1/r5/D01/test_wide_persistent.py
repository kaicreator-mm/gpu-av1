import unittest
from wide_persistent import Timing,GOP
from wide_reference import wide_owner,FRAME
class PersistentTests(unittest.TestCase):
    def test_actual_owner_120_and_scene_change(self):
        import encode_cli
        a=bytes(FRAME);b=bytes([255])*FRAME
        o=wide_owner(GOP,fixed=True)
        prev=None;keys=[]
        for i in range(121):
            cur=a if i%2==0 else b
            p=o.begin(i,cur,prev)
            if p.key:keys.append(i)
            else:self.assertIs(o.get(i,p.generation),p.reference)
            o.publish_selected(p,cur);prev=cur
        self.assertEqual(keys,[0,120]);self.assertEqual(o.next_index,121);self.assertEqual(o.generation,2)
        self.assertLessEqual(len({id(s[2]) for s in o.slots}),4)
    def test_continuous_timing_and_pool(self):
        t=Timing();slots=[0]*8
        for i in range(120):
            t.admit(i,b'x'*1000,900)
            if i:slots[(i-1)%3]=i
            t.commit(i,slots)
        self.assertEqual(t.n,120);self.assertLessEqual(t.peak_pool,10);self.assertLessEqual(t.peak_bits,12000000)
        with self.assertRaises(ValueError):t.admit(121,b'x'*1000,900)
    def test_packet_cap(self):
        t=Timing()
        with self.assertRaisesRegex(ValueError,'packet cap'):t.admit(0,b'x'*50001,49900)
if __name__=='__main__':unittest.main()
