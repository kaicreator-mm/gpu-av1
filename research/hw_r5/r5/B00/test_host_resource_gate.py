import unittest
from host_resource_gate import GIB,fields,admit_host,verify_window
class TestResources(unittest.TestCase):
    def sample(self,**kw):
        return dict(dict(available_bytes=56*GIB,total_bytes=64*GIB,swap_used_bytes=GIB,
            swap_in_pages=10,swap_out_pages=12,timestamp_ns=1,boot_id="boot",affinity=list(range(16))),**kw)
    def test_parse(self):
        self.assertEqual(fields("MemAvailable: 12 kB\n",{"MemAvailable"},kib=True),{"MemAvailable":12288})
        for s in ("","MemAvailable: 12 MB","MemAvailable: -1 kB","MemAvailable: 1 kB\nMemAvailable: 2 kB"):
            with self.assertRaises(ValueError):fields(s,{"MemAvailable"},kib=True)
    def test_admission(self):
        s=self.sample()
        self.assertEqual(admit_host(s,host_bytes=48*GIB,pinned_bytes=GIB,threads=16)["host_limit_bytes"],48*GIB)
        for host,pin,threads in ((49*GIB,0,1),(2*GIB,2*GIB,1),(GIB,0,17),(GIB,0,0)):
            with self.assertRaises(ValueError):admit_host(s,host_bytes=host,pinned_bytes=pin,threads=threads)
        with self.assertRaises(ValueError):admit_host(self.sample(available_bytes=9*GIB),host_bytes=2*GIB,pinned_bytes=0,threads=1)
    def test_window(self):
        a=self.sample()
        b=self.sample(timestamp_ns=2)
        self.assertEqual(verify_window([a,b])["swap_out_pages"],0)
        for patch in (dict(swap_in_pages=11),dict(swap_out_pages=13),dict(swap_in_pages=9),
                      dict(available_bytes=7*GIB),dict(boot_id="other"),dict(affinity=[1,2])):
            with self.assertRaises(ValueError):verify_window([a,dict(b,**patch)])
        self.assertEqual(verify_window([a,dict(b,swap_in_pages=11)],diagnostic_swapin=True)["swap_in_pages"],1)
        with self.assertRaises(ValueError):verify_window([a,dict(b,swap_out_pages=13)],diagnostic_swapin=True)
