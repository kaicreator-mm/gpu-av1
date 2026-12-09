#!/usr/bin/env python3
"""Exact actual I-candidate replay using retained SM70 integer inverse."""
import argparse
import collections
import ctypes as C
import importlib.util
import json
import pathlib
import statistics
import struct
import time

SCAN=(0,1,32,64,33,2,3,34,65,96,128,97,66,35,4,5)
RECORD=4192
OUTPUT=4104

def need(x,reason):
    if not x: raise RuntimeError(reason)

def read_capture(path):
    raw=path.read_bytes()
    need(len(raw)%RECORD==0 and 0<len(raw)<=32768*RECORD,'capture extent')
    rows=[]
    for i in range(len(raw)//RECORD):
        r=raw[i*RECORD:(i+1)*RECORD]
        n,q,id,p,*coeff=struct.unpack_from('<20i',r)
        oid,status=struct.unpack_from('<2i',r,80)
        ns=struct.unpack_from('<Q',r,4184)[0]
        need(n in (16,32,64) and q==208 and id==oid==i and 0<=p<=255 and status>=0 and ns>0,'capture identity')
        need(abs(coeff[0])<=1023 and all(abs(v)<=63 for v in coeff[1:]),'coefficient domain')
        dense=[0]*1024;tw=min(n,32)
        for k,v in zip(SCAN,coeff):dense[k//32*tw+k%32]=v
        compact=struct.pack('<3i1024h',n,q,id,*dense)+bytes([p])*(n*n)+bytes(4096-n*n)
        rows.append((n,r[:80],compact,r[80:4184],ns))
    return rows

def check_output(rows,raw):
    need(len(raw)==len(rows)*OUTPUT,'result extent')
    for i,(n,_,__,expected,___) in enumerate(rows):
        got=raw[i*OUTPUT:(i+1)*OUTPUT]
        need(got[:8]==expected[:8],'identity/status mismatch')
        if struct.unpack_from('<i',expected,4)[0]==0:
            need(got[8:8+n*n]==expected[8:8+n*n],'reconstruction mismatch')

def replay(driver,cubin,rows):
    result=[]
    with driver.Device(cubin) as d:
        for mode,name,k,width in [('compact','inverse_sm70_fused',2,6156),('sparse','intra_sparse_inverse_sm70',1,80)]:
            f=d.function(name)
            inp,out=d.reserve([128*width,128*OUTPUT])
            a,b=d.event(),d.event()
            def call(batch,measure=False):
                start=time.perf_counter_ns()
                d.upload(inp,b''.join(x[k] for x in batch));d.memset(out,255,len(batch)*OUTPUT)
                d.record(a,None);d.invoke(f,len(batch),64,[inp,out,driver.U(len(batch))]);d.record(b,None);d.event_sync(b)
                ms=driver.F();d.elapsed(C.byref(ms),a,b)
                data=d.download(out,len(batch)*OUTPUT);wall=time.perf_counter_ns()-start
                check_output(batch,data)
                return ms.value,wall/1e6
            for i in range(0,len(rows),128):call(rows[i:i+128])
            samples=[]
            for count in (1,2,8,32,128):
                # Contiguous real calls; same prefix across both formats.
                batch=rows[:count];need(len(batch)==count,'timing scope')
                call(batch)
                times=[call(batch,True) for _ in range(15)]
                samples.append(dict(batch=count,kernel_ms=statistics.median(x[0] for x in times),
                                    roundtrip_ms=statistics.median(x[1] for x in times),
                                    cpu_call_ms=sum(x[4] for x in batch)/1e6,bytes_in=count*width))
            result.append(dict(mode=mode,verified=len(rows),samples=samples))
            d.release(out);d.release(inp)
        hw=d.hardware_profile
    return dict(hardware=hw,records=len(rows),shapes=dict(collections.Counter(x[0] for x in rows)),
                cpu_inverse_ms=sum(x[4] for x in rows)/1e6,results=result,cleanup=True)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for x in ('repo','capture','candidate','cubin','receipt'):p.add_argument('--'+x,type=pathlib.Path,required=True)
    a=p.parse_args()
    root=a.repo; v=root/'research/hw_r5/r4/V02'
    spec=importlib.util.spec_from_file_location('driver',root/'research/hw_r5/tasks/S05/device-chain/nvrtc_driver.py')
    d=importlib.util.module_from_spec(spec);spec.loader.exec_module(d)
    paths=[root/'research/g06e/inverse.cu',root/'native/modules/codec-av1/physical/include/gav1/compact_inverse_wire.hpp',
           v/'compact_inverse.cu',v/'resident-prepare-sm70.cu',v/'resident-chain-sm70.cu',a.candidate]
    rows=read_capture(a.capture)
    cubin=d.compile_kernel(b'\n'.join(x.read_bytes() for x in paths));a.cubin.write_bytes(cubin)
    result=replay(d,cubin,rows);a.receipt.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result),flush=True)
if __name__=='__main__':main()
