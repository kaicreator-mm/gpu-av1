import unittest
from activity_metrics import measure
class Tests(unittest.TestCase):
    def fixture(self):
        def e(i,k,a,b,task="use",**kw):return dict(id=i,kind=k,start_ns=a,end_ns=b,task=task,**kw)
        return dict(schema="hw-r3.activity.v1",clock="correlated_monotonic_ns",window_ns=[0,100],tasks={"use":"consumed","waste":"discarded"},events=[
            e(0,"cpu_run",0,30,core=0),e(1,"cpu_run",15,40,core=1),
            e(2,"gpu_kernel",20,60),e(3,"gpu_kernel",30,70),
            e(4,"h2d",10,25,bytes=16,object="source"),e(5,"d2h",55,75,bytes=8,object="summary"),
            e(6,"gpu_kernel",75,90,task="waste"),e(7,"h2d",80,85,task="waste",bytes=4,object="discarded"),e(8,"wait",40,55)])
    def test_union_and_useful(self):
        r=measure(self.fixture())
        self.assertEqual(r["cpu_core_busy_ns"],55);self.assertEqual(r["cpu_union_ns"],40)
        self.assertEqual(r["gpu_kernel_union_ns"],65);self.assertEqual(r["useful_gpu_union_ns"],50)
        self.assertEqual(r["useful_cpu_gpu_overlap_ns"],20);self.assertEqual(r["useful_copy_compute_overlap_ns"],20)
        self.assertEqual(r["traffic_bytes"],{"h2d":20,"d2h":8});self.assertEqual(r["discarded_traffic_bytes"],{"h2d":4})
    def test_reject_submission_as_execution(self):
        t=self.fixture();t["events"][2]["kind"]="gpu_submit"
        with self.assertRaisesRegex(RuntimeError,"activity kind"):measure(t)
    def test_reject_unattributed_and_clock(self):
        t=self.fixture();t["events"][0]["task"]="missing"
        with self.assertRaisesRegex(RuntimeError,"unattributed"):measure(t)
        t=self.fixture();t["clock"]="uncorrelated"
        with self.assertRaisesRegex(RuntimeError,"clock"):measure(t)
    def test_reject_overlap_on_core(self):
        t=self.fixture();t["events"][1]["core"]=0
        with self.assertRaisesRegex(RuntimeError,"core overlap"):measure(t)
if __name__=="__main__":unittest.main(verbosity=2)
