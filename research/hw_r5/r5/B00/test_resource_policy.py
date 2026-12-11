import copy
import unittest
from host_resource_gate import verify_window, GIB
from resource_policy import formal_host_window, verify_prefix_resource, POLICY, OWNER_RESOURCE_REF


def samples():
    first = dict(available_bytes=60*GIB,total_bytes=62*GIB,swap_used_bytes=400000000,
                 swap_in_pages=4470941,swap_out_pages=12324576,timestamp_ns=100,
                 boot_id='test-boot',affinity=list(range(16)))
    return [first,dict(first,timestamp_ns=200)]


def envelope(s, new=True):
    e=dict(resource_samples=s,host_window=formal_host_window(s) if new else verify_window(s),
           cgroup=dict(swap_max=0,swap_current=0))
    if new:e['owner_resource_ref']=OWNER_RESOURCE_REF
    return e


class PolicyTest(unittest.TestCase):
    def test_five_pages_observed(self):
        s=samples();s[1]['swap_in_pages']+=5
        w=formal_host_window(s)
        self.assertEqual(w['swap_in_pages'],5)
        self.assertTrue(w['host_swapin_observed'])
        self.assertEqual(w['resource_policy'],POLICY)
        self.assertFalse(w['formal_authority'])
        self.assertEqual(verify_prefix_resource(envelope(s)),w)
    def test_historical_strict(self):
        s=samples();e=envelope(s,False)
        self.assertEqual(verify_prefix_resource(e),e['host_window'])
        s[1]['swap_in_pages']+=5
        with self.assertRaisesRegex(ValueError,'active swap-in'):verify_prefix_resource(e)
    def test_zero_swap_in(self):
        e=envelope(samples());self.assertFalse(verify_prefix_resource(e)['host_swapin_observed'])
    def test_swap_out(self):
        s=samples();s[1]['swap_out_pages']+=1
        with self.assertRaisesRegex(ValueError,'active swap-out'):formal_host_window(s)
    def test_pressure(self):
        s=samples();s[1]['available_bytes']=7*GIB
        with self.assertRaisesRegex(ValueError,'host pressure'):formal_host_window(s)
    def test_counter_regression(self):
        s=samples();s[1]['swap_in_pages']-=1
        with self.assertRaisesRegex(ValueError,'counter regression'):formal_host_window(s)
    def test_clock_boot_affinity(self):
        for key,value in [('timestamp_ns',99),('boot_id','other'),('affinity',[0])]:
            s=samples();s[1][key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):formal_host_window(s)
    def test_policy_authority(self):
        for value in (None,'other'):
            e=envelope(samples());e['owner_resource_ref']=value
            with self.assertRaisesRegex(ValueError,'policy authority'):verify_prefix_resource(e)
    def test_receipt_drift(self):
        e=envelope(samples());e['host_window']['swap_in_pages']=5
        with self.assertRaisesRegex(ValueError,'witness mismatch'):verify_prefix_resource(e)
    def test_workload_swap(self):
        for field in ('swap_max','swap_current'):
            e=envelope(samples());e['cgroup'][field]=4096
            with self.assertRaisesRegex(ValueError,'workload swap'):verify_prefix_resource(e)

if __name__=='__main__':unittest.main()
