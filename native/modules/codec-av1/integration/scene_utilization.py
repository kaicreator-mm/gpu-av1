"""Bounded telemetry over the monitored physical worker lifetime."""
import subprocess
from panel_host import gpu_sample
from schedule_portfolio import need

def sampled_gpu(path,budget):
    r=gpu_sample(path,budget)
    text=subprocess.check_output(['nvidia-smi','--query-gpu=utilization.gpu,utilization.memory','--format=csv,noheader,nounits'],text=True,timeout=5)
    g,m=map(int,text.strip().split(','))
    need(0<=g<=100 and 0<=m<=100,'GPU utilization sample domain')
    return dict(r,gpu_util=g,memory_util=m)

def summary(rows):
    need(type(rows) is list and len(rows)>1,'GPU utilization extent')
    g=[r['gpu_util'] for r in rows];m=[r['memory_util'] for r in rows]
    need(all(type(v) is int and 0<=v<=100 for v in g+m),'GPU utilization bounds')
    active=[r['gpu_util'] for r in rows if r['processes']>0]
    need(active and all(a['monotonic_ns']<b['monotonic_ns'] for a,b in zip(rows,rows[1:])),'GPU utilization order')
    return dict(samples=len(g),active_samples=len(active),mean_gpu_percent=sum(g)/len(g),mean_active_gpu_percent=sum(active)/len(active),peak_gpu_percent=max(g),mean_memory_percent=sum(m)/len(m),gpu_ge90_samples=sum(v>=90 for v in g),sampled_not_sm_occupancy=True)
