import unittest
from runner import counters,pressure,summarize

class Telemetry(unittest.TestCase):
    def test_cpu(self):
        self.assertEqual(counters('usage_usec 123\nuser_usec 100\n')['usage_usec'],123)
        with self.assertRaises(ValueError): counters('usage_usec 1\nusage_usec 2')
    def test_pressure(self):
        self.assertEqual(pressure('some avg10=0.00 avg60=0.00 avg300=0.00 total=2\nfull avg10=0.00 total=1'),{'some':2,'full':1})
    def test_summary(self):
        def s(t,u,g,psi):
            return dict(monotonic_ns=t-10,sample_end_ns=t,processes=2,utilization_gpu=g,cpu_stat={'usage_usec':u},pressure={k:{'some':psi} for k in ('cpu','memory','io')})
        a,b=s(100,20,25,2),s(1000100,1020,75,3)
        r=summarize([a,b],2)
        self.assertEqual(r['mean_active_gpu_percent'],50)
        self.assertEqual(r['cpu_admitted_capacity_fraction'],.5)
        with self.assertRaises(ValueError): summarize([b,a],2)
        b['pressure']['cpu']['some']=1
        with self.assertRaises(ValueError): summarize([a,b],2)

if __name__=='__main__': unittest.main()
