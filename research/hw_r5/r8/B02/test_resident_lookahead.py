"""Existing provider lifecycle and actual native numeric producer, CPU only."""
import unittest,struct
from types import SimpleNamespace
from dataclasses import replace
from unittest.mock import patch
import codec_aligned  # inherited codec import path bootstrap
import ac_wire as ac
import adaptive_partition as ap
from resident_dispatch import bind_deferred
from wide_frontier_binding import RollingWaveBinding
from resource_contract import FrameEpoch,BufferTransaction
from motion_frontier import prepare,MOTION
from score_scheduler import ScoreWave
from group_fill import batches
from resident_lookahead import ResidentLookahead,resident_scope
from test_motion_frontier import MotionWave
from test_resident_dispatch import gpu

class Tests(unittest.TestCase):
    def setUp(self):
        f=MotionWave();f.setUp();self.rs=f.requests
        self.g=gpu()
        self.g.native.max_frames=4;self.g.native.blocks_per_frame=1530
        self.g.source_frame=f.f
        self.g.wave=ScoreWave("cuda_frontier",ac.scan_for,ac.validate_coeff,resident=f.f,motion_prepare=prepare)
        self.g.source_frame.completed=lambda requests:None
        self.o=SimpleNamespace(active=None,failed=False)
        e=FrameEpoch(f.f.capacity,4);e.owner=self.o;self.g.epoch=e
        self.g.partition_search=lambda *a:None
        self.p=bind_deferred(self.g)
        self.b=RollingWaveBinding(self.g,self.o)
        self.g.submit_score_wave=self.b.submit;self.g.consume_score_wave=self.b.consume
        self.l=ResidentLookahead(ap.encode_frame,self.g,self.o,self.b,self.p)
    def start(self):
        self.o.active=SimpleNamespace(key=False,index=1,selected_index=0,reference=bytes(self.g.source_frame.capacity))
        self.g.epoch.active=(1,0);self.l.active=self.o.active
        return next(batches((self.rs,),ac.scan_for,ac.validate_coeff,self.g.source_frame))
    def test_real_provider_transactions(self):
        b=self.start();values=self.l.dispatch(b)
        self.assertEqual(len(values),9)
        self.assertEqual(self.g.d.calls,["upload","sentinel","kernel","record","wait","download"])
        self.assertEqual(self.g.transaction.state,"ready");self.assertEqual(self.g.wave.state,"ready")
        self.assertEqual(self.g.epoch.requests,9)
        self.assertEqual(self.g.metrics["frontier_batches"],1)
        self.assertEqual(self.g.wave.waves,1)
        self.assertEqual(self.g.wave.dispatches,{"cuda.sm70.resident_source":1})
        self.assertIsNone(self.p.pending)
    def test_wait_failure_latches(self):
        b=self.start()
        def fail(*a):raise RuntimeError("injected wait")
        self.g.d.event_sync=fail
        with self.assertRaisesRegex(RuntimeError,"injected wait"):self.l.dispatch(b)
        self.assertTrue(self.g.failed and self.b.failed and self.l.failed and self.g.wave.failed)
        self.assertEqual(self.g.transaction.state,"poisoned")
        self.assertIsNotNone(self.p.pending)
        count=len(self.g.d.calls)
        with self.assertRaises(ValueError):self.l.dispatch(b)
        self.assertEqual(len(self.g.d.calls),count)
    def test_epoch_refused_before_upload(self):
        b=self.start();self.g.epoch.active=(1,-1)
        with self.assertRaises(ValueError):self.l.dispatch(b)
        self.assertFalse(self.g.d.calls)
    def test_scope_restoration(self):
        import candidate_scope as cs,wide_persistent as wp,wide_frontier_binding as wb
        from pathlib import Path
        import hashlib
        p=Path("/home/cc/build/hw-r5-r6/a01-anchor-probe-755b114/packed_anchor_session.so")
        old=cs.bind_deferred,wp.encode_stream,wb.RollingWaveBinding
        with resident_scope(packed_pin=dict(path=str(p),sha256=hashlib.sha256(p.read_bytes()).hexdigest())):
            self.assertNotEqual((cs.bind_deferred,wp.encode_stream,wb.RollingWaveBinding),old)
        self.assertEqual((cs.bind_deferred,wp.encode_stream,wb.RollingWaveBinding),old)
if __name__=="__main__":unittest.main()
