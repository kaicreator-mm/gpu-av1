import unittest
from dataclasses import dataclass
from types import SimpleNamespace
from wide_frontier_binding import RollingWaveBinding

@dataclass(frozen=True)
class Request:
    frame:int=2;reference_epoch:int=1;plane:int=0;child:tuple=()

class Device:
    def submit_score_wave(self,r):self.bound=r;self.token=object();return self.token
    def consume_score_wave(self,t,r):
        assert t is self.token and any(x is r for x in self.bound);return r.plane

class Tests(unittest.TestCase):
    def setUp(self):
        self.d=Device();self.p=SimpleNamespace(index=2,key=False,selected_index=0);self.o=SimpleNamespace(active=self.p,failed=False);self.b=RollingWaveBinding(self.d,self.o)
        self.r=(Request(),Request(plane=1),Request(plane=2))
    def test_remap_and_order(self):
        t=self.b.submit(self.r);self.assertEqual([r.reference_epoch for r in self.d.bound],[0,0,0]);self.assertEqual([self.b.consume(t,r) for r in self.r],[0,1,2]);self.assertIsNone(self.b.pending)
        self.assertEqual(self.b.finish(dict(frame_epoch={'admitted_frontier_groups':3},frontier_groups=3,frontier_batches=1,frontier_saved_launches=2))['remapped_groups'],3)
    def test_order_rejected(self):
        t=self.b.submit(self.r)
        with self.assertRaisesRegex(ValueError,'identity/order'):self.b.consume(t,self.r[1])
        self.assertTrue(self.b.failed)
    def test_stale_epoch(self):
        with self.assertRaisesRegex(ValueError,'request identity'):self.b.submit((Request(reference_epoch=0),))
    def test_owner_changes(self):
        t=self.b.submit(self.r);self.o.active=SimpleNamespace(index=2,key=False,selected_index=0)
        with self.assertRaisesRegex(ValueError,'identity/order'):self.b.consume(t,self.r[0])
    def test_incomplete_and_false_evidence(self):
        t=self.b.submit(self.r)
        with self.assertRaisesRegex(ValueError,'incomplete'):self.b.finish({})
        for r in self.r:self.b.consume(t,r)
        with self.assertRaisesRegex(ValueError,'actual work'):self.b.finish(dict(frame_epoch={'admitted_frontier_groups':3},frontier_groups=0,frontier_batches=0,frontier_saved_launches=0))
if __name__=='__main__':unittest.main()
