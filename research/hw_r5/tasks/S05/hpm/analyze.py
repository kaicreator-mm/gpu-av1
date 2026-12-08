#!/usr/bin/env python3
"""Analyze bounded HPM owner/worker observations, not GPU engine activity."""
import csv,json,sys,collections,pathlib
def need(ok,msg):
    if not ok:raise ValueError(msg)
def union(intervals):
    total=0;end=0
    for a,b in sorted(intervals):
        need(b>=a,'negative interval')
        if b>end:total+=b-max(end,a);end=b
    return total
def analyze(trace,receipt):
    x=json.load(open(receipt));start=x['hpm_service_begin_ns'];end=x['hpm_service_end_ns'];span=end-start
    need(span>0 and not x['hpm_dropped'],'invalid or truncated trace')
    tasks=collections.defaultdict(lambda:collections.defaultdict(list));prev={};n=0
    for row in csv.DictReader(open(trace)):
        lane,t,id,k,v=(int(row[key]) for key in ('lane','ns','task','kind','value'))
        need(start<=t<=end and t>=prev.get(lane,start),'clock ordering')
        prev[lane]=t;n+=1
        if id:tasks[id][k].append((t,lane,v))
        else:need(k==11,'unknown global event')
    need(n==x['hpm_events'],'event count')
    sums=collections.Counter();cpu=[];score=[];gather=[];dma=[];worker=collections.defaultdict(int);route=collections.Counter()
    for id,q in tasks.items():
        def one(k):
            need(len(q[k])==1,f'{id}: event {k} count');return q[k][0]
        i,r,s,f,d=(one(k) for k in (0,1,2,5,6))
        need(i[0]<=r[0]<=s[0]<=f[0]<=d[0],'owner order')
        rt=s[2];route[rt]+=1
        sums['dependency_wait_sum_ns']+=r[0]-i[0]
        sums['ready_to_submit_sum_ns']+=s[0]-r[0]
        sums['proof_to_finished_sum_ns']+=d[0]-f[0]
        need(len(q[7])==len(q[8]),'park/wake balance')
        for p,w in zip(q[7],q[8]):
            need(r[0]<=p[0]<=w[0]<=s[0],'park order')
            sums['park_sum_ns']+=w[0]-p[0]
        if rt==1:
            a,b=one(9),one(10)
            need(a[1]==b[1] and a[1]>0 and s[0]<=a[0]<=b[0]<=f[0] and 0<b[2]<=b[0]-a[0]+10000,'CPU worker order/clock')
            cpu.append((a[0],b[0]));worker[a[1]]+=b[2]
            sums['worker_handler_wall_sum_ns']+=b[0]-a[0]
            sums['worker_queue_sum_ns']+=a[0]-s[0]
            sums['worker_end_to_proof_sum_ns']+=f[0]-b[0]
        elif rt==2:
            p,g=one(3),one(4)
            need(s[0]<=p[0]<=g[0]<=f[0],'retained proof order')
            score.append((s[0],p[0]));gather.append((g[0],f[0]))
        elif rt==3:dma.append((s[0],f[0]))
        else:raise ValueError('unknown route')
    need(route[1]==x['cpu_batches'] and route[2]==x['gpu_batches'] and route[3]==x['dma_count'],'route accounting')
    need(len(tasks)+route[2]==x['proofs'],'proof accounting')
    if x['peak']==1:
        # CPU handlers, device and DMA logical intervals must not overlap
        # under same-route serial execution.
        all_intervals=cpu+score+gather+dma
        need(sum(b-a for a,b in all_intervals)==union(all_intervals),'serialized overlap')
    device=score+gather+dma
    intersection=union(cpu)+union(device)-union(cpu+device)
    return dict(schema='HPM-v1',service_wall_ns=span,events=n,routes=dict(route),sums=dict(sums),
        worker_thread_cpu_ns=dict(worker),worker_thread_cpu_total_ns=sum(worker.values()),
        worker_cpu_fraction_of_four_admitted_lanes=sum(worker.values())/(4*span),
        cpu_handler_wall_union_ns=union(cpu),
        gpu_score_owner_inflight_union_ns=union(score),gpu_gather_owner_inflight_union_ns=union(gather),
        dma_owner_inflight_union_ns=union(dma),
        cpu_handler_and_device_owner_inflight_intersection_ns=intersection,
        device_prefetch_cuda_event_ns=x['prefetch_ns'],
        device_prefetch_observed_score_overlap_ns=x['prefetch_score_overlap_ns'],
        unobserved={'gpu_kernel_busy_union':'no complete CUDA engine trace','sm_active':'no permitted counter measurement','copy_engine_busy_union':'no complete CUDA copy trace','critical_path':'not computed; task wait sums overlap','gpu_cpu_physical_overlap':'owner intervals are not device execution'})
if __name__=='__main__':print(json.dumps(analyze(sys.argv[1],sys.argv[2]),indent=2))
