import unittest
from scene_capacity4_windows import choose_layout
from panel_host import PanelHost,GIB

class Capacity(unittest.TestCase):
    def test_layout(self):
        costs=[180,7,50,180,25,150]
        p=choose_layout(costs)
        self.assertEqual(len(p),4)
        self.assertEqual(sorted(i for v in p for i in v),list(range(6)))
        self.assertEqual(max(sum(costs[i] for i in v) for v in p),180)
    def test_explicit_resource(self):
        kwargs=dict(scoped_long_frames=360,diagnostic_cpus=(0,1,2,3),gpu_budget=(4,4*GIB))
        with self.assertRaises(ValueError):PanelHost(None,**kwargs)
        self.assertEqual(PanelHost(None,**kwargs,scene_capacity4=True).gpu_budget,(4,4*GIB))
        kwargs['gpu_budget']=(4,5*GIB)
        with self.assertRaises(ValueError):PanelHost(None,**kwargs,scene_capacity4=True)
    def test_telemetry(self):
        from scene_utilization import summary
        s=summary([dict(monotonic_ns=i+1,processes=p,gpu_util=g,memory_util=2) for i,(p,g) in enumerate(((0,0),(4,95),(4,70)))])
        self.assertEqual(s['mean_active_gpu_percent'],82.5)
        self.assertEqual(s['gpu_ge90_samples'],1)
