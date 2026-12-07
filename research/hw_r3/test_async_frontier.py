"""Host-only event/lifetime and real reference integration.

Deferred transport emulator executes pinned native CPU inverse on
consumption, never CUDA. It deliberately keeps two outstanding slots
and checks immutable copies and reuse; no physical overlap claim.
"""
import argparse,ctypes as C,hashlib,json,os,struct,sys,unittest
from types import SimpleNamespace
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/"g06i"))
from encode_cli import NativeCPU,execute
from adaptive_gpu import AdaptiveGPU
from async_frontier import AsyncFrontier
from wide_mode import Mandatory
from wide_frontier import WIDE
from resource_contract import BufferTransaction,FrameEpoch
from driver import CAP
from test_fractional_batch_units import FakeDevice
from test_wide_frontier import req,G
from score_provider import Provider
import inverse_cli as abi
import ac_wire as ac

sha=lambda b:hashlib.sha256(b).hexdigest()
class DeferredIO:
    def __init__(self,d):
        self.d=d;self.pending={};self.storage=[];self.fault=None
    def pin(self,n):
        p=C.create_string_buffer(n);self.storage.append(p);return p
    def enqueue(self,s,raw,length,kernel,count):
        assert s not in self.pending and kernel=="adaptive_frontier"
        C.memmove(s.host_in,raw,len(raw))
        self.pending[s]=(bytes(raw),length,count)
        self.d.launches+=1
        if self.fault=="submit":raise RuntimeError("injected async enqueue fault")
    def finish(self,s,length):
        raw,n,count=self.pending.pop(s);assert n==length and C.string_at(s.host_in,len(raw))==raw
        if self.fault=="wait":raise RuntimeError("injected async completion fault")
        ds=[];pixels=[];offsets=[]
        for i in range(count):
            off,k,c,dst=struct.unpack_from("<IIII",raw,16*i)
            size,q=struct.unpack_from("<ii",raw,off);coeff=[0]*min(size,32)**2
            for pos,v in zip(ac.scan_for(size),struct.unpack_from("<16i",raw,off+8+64*k)):coeff[pos]=v
            p=off+8+64*c;src=raw[p:p+size*size];pred=raw[p+size*size:p+2*size*size]
            assert len(src)==len(pred)==size*size
            ds.append(dict(size=size,qindex=q,ordinal=i,coeff=coeff,prediction=list(pred)));pixels.append(src);offsets.append(dst)
        buf=C.create_string_buffer(count*abi.OUT*4)
        assert self.d.native.inverse(abi.packed(ds),buf,count,1)==0
        data=bytearray(length)
        for i,(dst,src) in enumerate(zip(offsets,pixels)):
            ticket,e=struct.unpack_from("<ii",buf.raw,i*abi.OUT*4)
            rec=struct.unpack_from("<"+"i"*len(src),buf.raw,(i*abi.OUT+5122)*4)
            sse=sum((a-b)**2 for a,b in zip(src,rec)) if not e else -1
            struct.pack_into("<iii",data,dst,ticket,e,sse)
            if not e:data[dst+12:dst+12+len(src)]=bytes(rec)
        if self.fault=="identity":struct.pack_into("<i",data,0,999)
        C.memmove(s.host_out,bytes(data),length)
        return C.string_at(s.host_out,length)
class HostSession:
    decode_frontier=AdaptiveGPU.decode_frontier
    def __init__(self,n):
        self.native=n;self.geometry=n.geometry;self.qindex=n.qindex
        self.d=FakeDevice(b"host-only");self.d.native=n
        self.failed=self.closed=False;self.wave=SimpleNamespace(state="ready")
        self.frontier_kernel="adaptive_frontier"
        self.alloc_sizes=(WIDE.layout.max_input,WIDE.layout.max_output)
        self.scratch=self.d.scratch_bound(self.frontier_kernel,64,64)
        self.d.reserve(list(self.alloc_sizes))
        self.transaction=BufferTransaction(self.alloc_sizes,self.scratch,CAP)
        self.epoch=FrameEpoch(n.geometry[0]*n.geometry[1]*3//2,n.max_frames)
        self.metrics={k:0 for k in ("batches","ac","compact_batches","compact_ac","wide_batches","wide_groups","wide_ac","frontier_batches","frontier_groups","frontier_ac","frontier_saved_launches","upload_bytes","download_bytes","wide_max_grid")}
        self.metrics["by_size"]={16:0,32:0,64:0}
class Units(unittest.TestCase):
    def create(self):
        n=NativeCPU(LIB,G,qindex=208,max_frames=4);s=HostSession(n)
        # Exact published reference epoch.
        raw=bytes(s.epoch.frame_bytes);s.epoch.begin(0,True,None);s.epoch.publish(0,raw);s.epoch.begin(1,False,raw)
        return s,AsyncFrontier(s,DeferredIO)
    def test_two_slots_and_backpressure(self):
        s,p=self.create()
        self.assertEqual(p.submit(((req(0),),)),[])
        self.assertEqual(p.submit(((req(1),),)),[])
        self.assertEqual(len(p.io.pending),2)
        self.assertNotEqual(p.slots[0].ps[0].value,p.slots[1].ps[0].value)
        self.assertIsNot(p.slots[0].host_in,p.slots[1].host_in)
        p.prep_started()
        ready=p.submit(((req(2),),))
        self.assertEqual(ready[0][0],(req(0),))
        self.assertEqual(len(p.io.pending),2)
        self.assertEqual([r[0][0] for r in p.drain()],[req(1),req(2)])
        p.require_drained();s.d.close();r=p.report(True)
        self.assertEqual((r["submitted"],r["completed"],r["peak_in_flight"],r["slot_reuses"],r["preparations_with_outstanding"]),(3,3,2,1,1))
        self.assertTrue(all(t["state"]=="retired" for t in r["slot_transactions"]))
    def test_failures_no_reuse(self):
        for fault in ("submit","wait","identity"):
            s,p=self.create();p.io.fault=fault
            with self.subTest(fault=fault),self.assertRaises(RuntimeError):
                p.submit(((req(0),),))
                list(p.drain())
            self.assertTrue(s.failed)
            with self.assertRaises(RuntimeError):p.submit(((req(1),),))
            with self.assertRaises(RuntimeError):p.require_drained()
            r=p.report(False)
            self.assertTrue(all(t["state"]=="poisoned" for t in r["slot_transactions"]))
    def test_admission_and_unretired(self):
        s,p=self.create();p.submit(((req(0),),))
        with self.assertRaises(RuntimeError):p.require_drained()
        with self.assertRaises(RuntimeError):p.submit(((req(4),),(req(0),)))
        self.assertTrue(p.failed)
    def test_aggregate_budget(self):
        s,_=self.create();s.transaction.cap=sum(s.alloc_sizes)+s.scratch
        with self.assertRaises(RuntimeError):AsyncFrontier(s,DeferredIO)
def actual(a):
    raw=a.input.read_bytes();ref=json.loads((ROOT/"hw_r3/results/b02/trace.json").read_text());assert sha(raw)==ref["input_sha256"]
    assert sha(a.native.read_bytes())=="3894789a975f48ff914d85ab224814a969fe97ee08d03e0e45373d7c7605cafe" and sha(a.motion.read_bytes())=="2534360932f30a6975b1edae6aeab59941e96c9b4fc6f80951bf2f4beebc5248"
    cpus=sorted(os.sched_getaffinity(0));assert cpus==[0,1]
    os.sched_setaffinity(0,{0})
    n=NativeCPU(a.native,(640,384),qindex=208,max_frames=4);p=Provider(a.lib,a.native,cpus)
    try:
        p.attach(n);s=HostSession(n);pool=AsyncFrontier(s,DeferredIO);p.async_pool=pool
        # Use actual published frame epochs. Normal root/child score
        # requests run through the existing persistent CPU provider.
        n.begin_frame=s.epoch.begin;n.publish_frame=s.epoch.publish
        cross=Mandatory(n,p,4)
        with cross.instrument():
            ivf,recon,ledger,_=execute(raw,(0,),n,a.motion,adaptive=True,adaptive_inter=True,rd_zero=True,partition_motion=True,half=True,intra_tx=True,tx_select=2)
        dig=sha(json.dumps(ledger,sort_keys=True,separators=(",",":")).encode())
        assert sha(ivf)==ref["ivf_sha256"] and sha(recon)==ref["recon_sha256"] and dig==ref["ledger_sha256"]
        l=cross.report();pool.require_drained();s.d.close();r=pool.report(True);narrow=p.report()
        assert r["peak_in_flight"]==2 and r["slot_reuses"]>0 and r["preparations_with_outstanding"]>0 and r["submitted"]==r["completed"]==l["cross_batches"]
        assert s.metrics["wide_ac"]==l["candidates_consumed"] and s.metrics["wide_groups"]==l["groups_consumed"]
        assert narrow["candidates"]+s.metrics["wide_ac"]==9758 and narrow["groups"]+s.metrics["wide_groups"]==5631
        result=dict(schema="hw-r3.p03.async-frontier-host.v1",exact=True,physical_cuda=False,frames=2,ivf_sha256=sha(ivf),recon_sha256=sha(recon),ledger_sha256=dig,wide_lookahead=l,async_frontier=r,wide_metrics=s.metrics,narrow_cpu=narrow,frame_epoch=s.epoch.report(),scope="actual CPU reference encode with deferred host transport emulator and existing native CPU inverse, same wide grouping and two-slot lifecycle; not GPU execution/overlap or speed evidence")
        a.out.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n");print(a.out.read_text())
    finally:p.close();os.sched_setaffinity(0,set(cpus))
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--native",type=Path,required=True)
    for name in ("lib","input","motion","out"):p.add_argument("--"+name,type=Path)
    a=p.parse_args();LIB=a.native
    if a.out:actual(a)
    else:unittest.main(argv=[sys.argv[0]],verbosity=2)
