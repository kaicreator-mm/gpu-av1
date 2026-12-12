import unittest,struct,time,statistics
from dataclasses import replace
from test_hybrid_dispatch import requests,Resident,ac
from motion_frontier import prepare
from subset_packed import subset_packed

class Tests(unittest.TestCase):
    def test_all_nonempty_subsets(self):
        for root in (32,64):
            for double in (False,True):
                r=requests(root)
                if double:r=tuple(replace(x,vectors=x.vectors*2) for x in r)
                packed=prepare(r,ac.scan_for,ac.validate_coeff,Resident())
                for mask in range(1,1<<len(r)):
                    idx=tuple(i for i in range(len(r)) if mask>>i&1)
                    want=prepare(tuple(r[i] for i in idx),ac.scan_for,ac.validate_coeff,Resident())
                    got=subset_packed(packed,r,idx)
                    self.assertEqual(got,want)
                    self.assertTrue(all(x.request is y.request for x,y in zip(got[2],want[2])))
    def test_bad_ticket(self):
        r=requests(32);raw,length,tickets=prepare(r,ac.scan_for,ac.validate_coeff,Resident())
        bad=bytearray(raw);struct.pack_into("<I",bad,0,0)
        for pack,idx in (((bytes(bad),length,tickets),(0,)),((raw,length+4,tickets),(0,)),((raw,length,tickets),(1,1))):
            with self.assertRaises(Exception):subset_packed(pack,r,idx)
    def test_benchmark(self):
        r=requests(32);packed=prepare(r,ac.scan_for,ac.validate_coeff,Resident())
        idx=tuple(i for i,x in enumerate(r) if x.size!=16)
        rr=tuple(r[i] for i in idx);resident=Resident()
        def old():return prepare(rr,ac.scan_for,ac.validate_coeff,resident)
        def new():return subset_packed(packed,r,idx)
        self.assertEqual(old(),new())
        times=[[],[]]
        for rep in range(5):
            for i,fn in ((0,old),(1,new)) if rep%2==0 else ((1,new),(0,old)):
                start=time.perf_counter_ns()
                for _ in range(2000):fn()
                times[i].append((time.perf_counter_ns()-start)/2000)
        print("subset_repack_ns",statistics.median(times[0]),statistics.median(times[1]),"speedup",statistics.median(times[0])/statistics.median(times[1]),flush=True)
if __name__=="__main__":unittest.main()
