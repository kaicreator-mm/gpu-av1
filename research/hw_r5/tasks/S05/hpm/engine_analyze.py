#!/usr/bin/env python3
"""CUDA event brackets; not a CUPTI engine-activity trace."""
import csv,json,sys,collections
from analyze import analyze,need,union
def merged(v):
    out=[]
    for a,b in sorted(v):
        if out and a<=out[-1][1]:out[-1]=(out[-1][0],max(out[-1][1],b))
        else:out.append((a,b))
    return out
def intersection(a,b):
    a=merged(a);b=merged(b);i=j=total=0
    while i<len(a) and j<len(b):
        x,y=a[i];u,v=b[j];total+=max(0,min(y,v)-max(x,u))
        if y<v:i+=1
        else:j+=1
    return total
def inspect(base):
    x=json.load(open(base+'.json'));h=analyze(base+'.hpm.csv',base+'.json')
    lo=x['device_origin_lower_ns'];hi=x['device_origin_upper_ns']
    need(0<lo<=hi<=x['hpm_service_begin_ns'] and not x['device_dropped'],'origin or dropped')
    host=collections.defaultdict(dict);cpu=[]
    for row in csv.DictReader(open(base+'.hpm.csv')):
        i,k,t,v=(int(row[f]) for f in ('task','kind','ns','value'))
        if k in (2,3,4,5,9,10):host[i][k]=(t,v)
    for q in host.values():
        if 9 in q:cpu.append((q[9][0],q[10][0]))
    kinds=collections.defaultdict(list);tasks=collections.defaultdict(dict);streams=collections.defaultdict(list);bytes_=collections.Counter()
    for row in csv.DictReader(open(base+'.device.csv')):
        i,s,k,a,b,n=(int(row[f]) for f in ('task','stream','kind','begin_ns','end_ns','bytes'))
        need(0<=a<=b and k in range(8) and i in host and k not in tasks[i],'interval identity')
        tasks[i][k]=(a,b,s,n);kinds[k].append((a,b));streams[s].append((a,b));bytes_[k]+=n
    need(sum(map(len,kinds.values()))==x['device_events']==7*x['gpu_batches']+x['dma_count'],'interval count')
    need(len(tasks)==x['gpu_batches']+x['dma_count'],'task count')
    # Origin bracket plus 20us diagnostic allowance for drift/rounding,
    # not a certified clock error bound.
    violations=0;worst=0;lag=[];gap=[]
    for i,q in tasks.items():
        r=host[i];rt=r[2][1]
        need(set(q)==(set(range(7)) if rt==2 else {7}) and rt in (2,3),'route')
        prev=-1
        for k,(a,b,s,n) in sorted(q.items()):
            need(a>=prev,'same-task device order');prev=b
            begin=r[4][0] if k in (4,5,6) else r[2][0]
            end=r[3][0] if k<=3 else r[5][0]
            delta=max(0,begin-(a+hi),b+lo-end)
            worst=max(worst,delta)
            if delta>20000:violations+=1
        if rt==2:
            lag.append(r[3][0]-(q[3][1]+(lo+hi)//2))
            gap.append(q[4][0]-q[3][1])
    need(not violations,f'clock correlation violations {violations} worst {worst}')
    for s,v in streams.items():need(sum(b-a for a,b in v)==union(v),'same-stream overlap')
    need(bytes_[0]+bytes_[4]+bytes_[7]==x['h2d']-2*984960 and bytes_[3]+bytes_[6]==x['d2h'],'transfer bytes')
    kernels=kinds[2]+kinds[5];up=kinds[0]+kinds[4]+kinds[7];down=kinds[3]+kinds[6]
    dev=[z for v in kinds.values() for z in v]
    if x['peak']==1:need(sum(b-a for a,b in dev)==union(dev),'serial device overlap')
    mid=(lo+hi)//2;shifted=[(a+mid,b+mid) for a,b in kernels]
    owner=x['owner_cpu_ns'];parts={k:x[k] for k in ('poll_cpu_ns','launch_cpu_ns','consume_cpu_ns','finalize_cpu_ns','source_cpu_ns')}
    need(sum(parts.values())<=owner and x['validation_cpu_ns']<=parts['finalize_cpu_ns'] and x['prepare_cpu_ns']<=parts['launch_cpu_ns'],'owner accounting')
    parts['unattributed_cpu_ns']=owner-sum(parts.values())
    return dict(schema='HPM-engine-v1',host=h,origin_span_ns=hi-lo,clock_correlation_worst_ns=worst,
       stream_interval_count=x['device_events'],kind_union_ns={k:union(v) for k,v in kinds.items()},kind_sum_ns={k:sum(b-a for a,b in v) for k,v in kinds.items()},kind_bytes=dict(bytes_),
       kernel_union_ns=union(kernels),h2d_union_ns=union(up),d2h_union_ns=union(down),device_union_ns=union(dev),
       kernel_copy_intersection_ns=intersection(kernels,up+down),frame_kernel_intersection_ns=intersection(kernels,kinds[7]),h2d_d2h_intersection_ns=intersection(up,down),
       approx_cpu_handler_kernel_intersection_ns=intersection(cpu,shifted),score_proof_to_owner_lag_ns=lag,score_to_gather_gap_ns=gap,
       owner_cpu_parts=parts,validation_cpu_ns=x['validation_cpu_ns'],prepare_cpu_ns=x['prepare_cpu_ns'],
       limitations='CUDA event brackets can include submission and queue gaps; not SM occupancy, precise engine activity, or critical-path proof. Cross-clock overlap uses midpoint origin, drift unmeasured. Host CPU handler wall overlap is not exact on-core overlap.')
if __name__=='__main__':print(json.dumps(inspect(sys.argv[1]),indent=2))
