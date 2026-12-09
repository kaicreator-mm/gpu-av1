#!/usr/bin/env python3
"""Full captured I-candidate trace replay; no assertion of causal independence."""
import argparse
import ctypes as C
import hashlib
import importlib.util
import json
import pathlib
import statistics
import time

def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    return m

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('repo','capture','cubin','receipt'):p.add_argument('--'+name,type=pathlib.Path,required=True)
    p.add_argument('--capture-sha',required=True);p.add_argument('--cubin-sha',required=True)
    a=p.parse_args()
    assert hashlib.sha256(a.capture.read_bytes()).hexdigest()==a.capture_sha
    cubin=a.cubin.read_bytes();assert hashlib.sha256(cubin).hexdigest()==a.cubin_sha
    r=load('replay',pathlib.Path(__file__).with_name('intra-inverse-replay.py'))
    driver=load('driver',a.repo/'research/hw_r5/tasks/S05/device-chain/nvrtc_driver.py')
    rows=r.read_capture(a.capture);observations=[]
    with driver.Device(cubin) as d:
        out,compact,sparse=d.reserve([128*r.OUTPUT,128*6156,128*80])
        start,end=d.event(),d.event()
        arms=[('compact',d.function('inverse_sm70_fused'),compact,2,6156),
              ('sparse',d.function('intra_sparse_inverse_sm70'),sparse,1,80)]
        for rep in range(2):
            for count in (1,2,8,32,128):
                for mode,fn,inp,k,width in (arms if rep==0 else reversed(arms)):
                    gpu_ms=0.;wall_ns=0;groups=0
                    def call(batch):
                        t=time.perf_counter_ns()
                        d.upload(inp,b''.join(x[k] for x in batch));d.memset(out,255,len(batch)*r.OUTPUT)
                        d.record(start,None);d.invoke(fn,len(batch),64,[inp,out,driver.U(len(batch))]);d.record(end,None);d.event_sync(end)
                        ms=driver.F();d.elapsed(C.byref(ms),start,end)
                        raw=d.download(out,len(batch)*r.OUTPUT);ns=time.perf_counter_ns()-t
                        r.check_output(batch,raw)
                        return ms.value,ns
                    call(rows[:count]) # warmup outside measurement
                    for i in range(0,len(rows),count):
                        ms,ns=call(rows[i:i+count]);gpu_ms+=ms;wall_ns+=ns;groups+=1
                    row=dict(mode=mode,batch=count,repetition=rep,groups=groups,verified=len(rows),
                             kernel_sum_ms=gpu_ms,roundtrip_sum_ms=wall_ns/1e6,
                             h2d_bytes=len(rows)*width,d2h_bytes=len(rows)*r.OUTPUT)
                    observations.append(row);print(json.dumps(row),flush=True)
        hw=d.hardware_profile
    summary=[]
    for mode in ('compact','sparse'):
        for count in (1,2,8,32,128):
            match=[x for x in observations if x['mode']==mode and x['batch']==count]
            summary.append(dict(mode=mode,batch=count,**{k:statistics.median(x[k] for x in match)
                                for k in ('kernel_sum_ms','roundtrip_sum_ms','h2d_bytes','d2h_bytes')}))
    result=dict(scope='offline natural-order trace grouping; readiness not proven',records=len(rows),
                cpu_inverse_ms=sum(x[4] for x in rows)/1e6,hardware=hw,observations=observations,summary=summary,cleanup=True)
    a.receipt.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(dict(summary=summary,cpu_inverse_ms=result['cpu_inverse_ms'])),flush=True)
if __name__=='__main__':main()
