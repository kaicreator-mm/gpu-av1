import struct,unittest
from dataclasses import replace
from test_motion_frontier import MotionWave
from motion_frontier import prepare,MOTION
from ready_aggregate import groups,pack,split
from adaptive_gpu import AdaptiveGPU
import ac_wire as ac

class Tests(unittest.TestCase):
    def setUp(self):
        f=MotionWave();f.setUp();self.f=f.f
        # Real SourceFrame region validation: two distinct leaf positions
        # within the same immutable frame/reference epoch.
        a=f.requests[:3]
        b=tuple(replace(r,x=2,ordinal=r.ordinal+3) for r in a)
        c=tuple(replace(r,x=4,ordinal=r.ordinal+6) for r in a)
        self.waves=(a,b,c)
    def test_aggregate_exact_payload(self):
        b=pack(self.waves,ac.scan_for,ac.validate_coeff,self.f)
        raw,out,ts=b.packed
        self.assertEqual(len(ts),9)
        self.assertEqual(b.requests,tuple(r for w in self.waves for r in w))
        i=0;offset=0
        for wave in self.waves:
            old,length,tickets=prepare(wave,ac.scan_for,ac.validate_coeff,self.f)
            for j,t in enumerate(tickets):
                a,local,c,o,src,stride=struct.unpack_from("<6I",old,24*j)
                aa,ll,cc,oo,ss,st=struct.unpack_from("<6I",raw,24*i)
                self.assertEqual((ll,cc,oo,ss,st),(local,c,o+offset,src,stride))
                n=t.request.size;size=8+64*c+n*n
                self.assertEqual(raw[aa:aa+size],old[a:a+size])
                self.assertIs(ts[i].request,t.request)
                self.assertEqual(ts[i].offset,t.offset+offset)
                i+=1
            offset+=length
        self.assertEqual(out,offset)
        self.assertLessEqual(len(raw),MOTION.layout.max_input)
    def test_actual_decoder_and_split(self):
        # Use real inherited decoder with a synthetic numeric result buffer.
        # This verifies ABI and mapping only, not physical CUDA execution.
        from types import SimpleNamespace
        b=pack(self.waves,ac.scan_for,ac.validate_coeff,self.f)
        raw,length,tickets=b.packed
        data=bytearray(length)
        for i,t in enumerate(tickets):
            r=t.request
            struct.pack_into("<iii",data,t.offset,i,0,i)
            data[t.offset+12:t.offset+12+r.size*r.size]=bytes([i])*r.size*r.size
        gpu=SimpleNamespace(metrics={"by_size":{16:0,32:0,64:0}})
        vals=AdaptiveGPU.decode_frontier(gpu,b.requests,b.packed,data)
        logical=split(b,vals)
        self.assertEqual([v[0]["sse"] for w in logical for v in w],list(range(9)))
        self.assertEqual(gpu.metrics["by_size"],{16:0,32:6,64:3})
        vals[0][0]["ordinal"]+=1
        with self.assertRaises(ValueError):split(b,vals)
    def test_credit_epoch_and_duplicates(self):
        a,b,c=self.waves
        self.assertEqual(tuple(groups((a,b,c,a))),((a,b,c),(a,)))
        for ws in ((a,a),(a,tuple(replace(r,reference_epoch=-1) for r in b)),(a,b,c,a)):
            with self.assertRaises(ValueError):pack(ws,ac.scan_for,ac.validate_coeff,self.f)
        with self.assertRaises(ValueError):pack((tuple(replace(r,reference_epoch=-1) for r in a),),ac.scan_for,ac.validate_coeff,self.f)
    def test_multi_vector_capacity(self):
        ws=tuple(tuple(replace(r,vectors=r.vectors*2) for r in w) for w in self.waves)
        b=pack(ws,ac.scan_for,ac.validate_coeff,self.f)
        self.assertEqual(len(b.packed[2]),18)
        self.assertLessEqual(b.packed[1],MOTION.layout.max_output)
        self.assertEqual(tuple(groups(ws+(ws[0],))),(ws,(ws[0],)))

if __name__=="__main__":unittest.main()
