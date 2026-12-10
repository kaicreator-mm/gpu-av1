import unittest
from cgroup_fixture import check,LIMIT
class TestLimits(unittest.TestCase):
    def test_controls(self):
        s=dict(memory_max=LIMIT,swap_max=0,memory_current=1024,memory_peak=2048,
            swap_current=0,pids_max=128,affinity=[0,1],events=dict(max=0,oom=0,oom_kill=0))
        check(s)
        for k,v in (("memory_max",LIMIT+1),("swap_max",1),("memory_peak",LIMIT+1),
                    ("swap_current",1),("pids_max",129),("affinity",[0,1,2]),
                    ("events",dict(max=1,oom=0,oom_kill=0)),("events",dict(max=0,oom=1,oom_kill=0))):
            with self.assertRaises(ValueError):check(dict(s,**{k:v}))
