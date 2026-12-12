import unittest,os
from pathlib import Path
from unittest.mock import patch
from matched_session_choice import candidate,choose
from stream_output import digest_file
class Matched(unittest.TestCase):
    def test_actual_triple(self):
        root=Path(os.environ['D01_TRIPLE_ROOT'])
        def pin(p):return dict(path=str(p.resolve()),sha256=digest_file(p))
        t=candidate(dict(manifest=pin(root/'q208-triple360.json'),report=pin(root/'.gpu-av1-stage-wmy_5gwc/encode/report.json'),resource=pin(root/'.gpu-av1-stage-wmy_5gwc/encode.resource.json')))
        self.assertEqual(t['wall_ns'],430149783311)
        self.assertEqual(t['sessions'],3)
        # Only the choice logic uses a synthetic dual arm; not physical evidence.
        d=dict(t,sessions=2,wall_ns=800_000_000_000,plan=dict(lanes=t['plan']['lanes'][:2],placements=[0,1,0]))
        def decide(a,b,**kw):
            with patch('matched_session_choice.candidate',side_effect=[a,b]):return choose({}, {}, **kw)
        kw=dict(max_sessions=3,max_device_bytes=3<<30)
        self.assertEqual(decide(d,t,**kw)['selected_sessions'],3)
        self.assertEqual(decide(d,t,max_sessions=2,max_device_bytes=3<<30)['selected_sessions'],2)
        self.assertEqual(decide(d,t,max_sessions=3,max_device_bytes=2<<30)['selected_sessions'],2)
        self.assertEqual(decide(dict(d,wall_ns=t['wall_ns']+1),t,**kw)['selected_sessions'],2)
        self.assertEqual(decide(dict(d,wall_ns=t['wall_ns']-1),t,**kw)['selected_sessions'],2)
        with self.assertRaises(ValueError):decide(d,dict(t,recon_sha256='0'*64),**kw)
        with self.assertRaises(ValueError):decide(d,dict(t,workload=dict(t['workload'],qindex=8)),**kw)
