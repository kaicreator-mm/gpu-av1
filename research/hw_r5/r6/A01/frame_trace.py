"""Verify bounded opt-in frame and GOP host clock traces, not CUDA engine intervals."""
import statistics
from measurement import require

FRAME_KEYS=('frame_start_ns','input_ready_ns','device_stage_begin_ns','encode_begin_ns','encode_end_ns','device_publish_begin_ns','device_publish_end_ns','worker_publish_ready_ns')
DISPATCH_KEYS=('input_begin_ns','launch_begin_ns','launch_return_ns','consume_begin_ns')

def ordered(obj,keys):
    vals=[obj[k] for k in keys]
    require(all(type(v) is int and v>0 for v in vals) and all(a<=b for a,b in zip(vals,vals[1:])),'trace clock order')
    return vals

def summary(values):
    require(bool(values) and min(values)>=0,'trace extent')
    vals=sorted(values)
    return dict(count=len(vals),median_ns=statistics.median(vals),p95_ns=vals[(95*len(vals)+99)//100-1],max_ns=vals[-1])

def frame_trace(rows, execution):
    require(len(rows)==360 and len(execution)==3,'trace extent')
    out={k:[] for k in ('worker_frame','input_prepare','source_stage_host','encode_host','device_publish_host','worker_to_parent_publish')}
    gops=[]
    for g,e in enumerate(execution):
        begin,launch,returned,consume=ordered(e['a01_dispatch_clock'],DISPATCH_KEYS)
        require(launch<=e['start_ns']<=e['end_ns']<=consume<=e['committed_ns'],'GOP boundary clock')
        gops.append(dict(gop=g,input_and_job_prepare_ns=launch-begin,launch_call_ns=returned-launch,launch_to_worker_start_ns=e['start_ns']-launch,worker_end_to_consume_ns=consume-e['end_ns'],consume_ns=e['committed_ns']-consume))
        previous=None
        for i,row in enumerate(rows[120*g:120*(g+1)]):
            ev=row['evidence']; s,ready,stage,enc,done,pub,pubdone,worker=ordered(ev['worker_frame']['a01_frame_clock'],FRAME_KEYS)
            parent=ev['a01_parent_publish_begin_ns']
            require(e['start_ns']<=s<=worker<=e['end_ns']<=consume<=parent<=e['committed_ns'],'frame/GOP clock binding')
            require(previous is None or previous<=s,'worker frame order');previous=worker
            for k,v in zip(out,(worker-s,ready-s,enc-stage,done-enc,pubdone-pub,parent-worker)):out[k].append(v)
    return dict(frames=360,gops=gops,metrics={k:summary(v) for k,v in out.items()},scope='host monotonic intervals; source_stage/device_publish include provider calls, not physical transfer duration; launch_to_worker_start includes process startup',physical_cuda_intervals=None)
