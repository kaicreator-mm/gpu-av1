"""Compare completed, bit-exact same-workload concurrency diagnostics.

This is an offline preference receipt, not execution admission. It does not
predict timings for other sources, Q values, policies, or GPU types.
"""
from observed_session_cost import load
from schedule_portfolio import need,digest
from gop_placement import GOP_DEADLINE_NS

def candidate(pins):
    need(type(pins) is dict and set(pins)=={'manifest','report','resource'},'matched evidence fields')
    m,r,z=(load(pins[k]) for k in ('manifest','report','resource'))
    c=r['context'];n=m['gpu_sessions'];frames=m['frames']
    need(type(n) is int and n in (2,3) and frames==360 and m['gop']==120 and m.get('stream_ordered_io') is True,'matched fixed360 scope')
    need(r['dual_decoder_exact'] is True and r['product_qualified'] is False and r['frames']==frames and r['keys']==[0,120,240],'matched completed stream')
    need(c['cli_manifest_id']==digest(m) and c['source_sha256']==m['source_sha256']==m['normalized_sha256'] and c['qindex']==m['qindex'] and c['gop']==120 and c['gpu_sessions']==c['peak_inflight_gops']==n,'matched report binding')
    need(z['status']=='SCOPED_RESOURCE_PASS' and z['exit_code']==0 and z['formal_authority'] is False and z['step']['cli_manifest_id']==digest(m),'matched resource binding')
    w=z['gpu_window'];need(w['peak_processes']==n and w['budget']==[n,n<<30] and 0<w['peak_bytes']<=n<<30,'matched GPU witness')
    plan=c['plan'];steps=c['execution']
    need(len(plan['lanes'])==n and len(steps)==len(plan['placements'])==3 and set(plan['placements'])==set(range(n)),'matched plan extent')
    need(all(l['route']=='rolling-motion' for l in plan['lanes']) and len({l['cpu'] for l in plan['lanes']})==n,'matched lane identity')
    last={};durations=[]
    for i,s in enumerate(steps):
        l=s['lane'];start=s['start_ns'];end=s['end_ns']
        need(s['gop']==i and l==plan['placements'][i] and type(start) is int and type(end) is int and 0<start<end<=s['committed_ns'] and start>=last.get(l,0),'matched ordered clocks')
        need(end-start<GOP_DEADLINE_NS,'matched worker deadline')
        last[l]=end;durations.append(end-start)
    wall=c['wall_ns']
    need(type(wall) is int and wall>=max(s['committed_ns'] for s in steps)-min(s['start_ns'] for s in steps)>0,'matched wall extent')
    workload={k:v for k,v in m.items() if k not in ('placement','gpu_sessions')}
    return dict(pins=pins,sessions=n,workload=workload,planner=m['placement']['planner'],plan=plan,wall_ns=wall,
                worker_ns=durations,peak_gpu_bytes=w['peak_bytes'],ivf_sha256=r['ivf_sha256'],recon_sha256=r['recon_sha256'])

def choose(a,b,*,max_sessions,max_device_bytes,min_gain_percent=5):
    need(type(max_sessions) is int and max_sessions in (2,3) and type(max_device_bytes) is int and max_device_bytes>0,'matched choice budget')
    need(type(min_gain_percent) is int and 0<=min_gain_percent<=100,'matched margin bound')
    x,y=sorted((candidate(a),candidate(b)),key=lambda r:r['sessions'])
    need((x['sessions'],y['sessions'])==(2,3) and x['workload']==y['workload'] and x['planner']==y['planner'],'matched workload mismatch')
    need(x['ivf_sha256']==y['ivf_sha256'] and x['recon_sha256']==y['recon_sha256'],'matched numerical mismatch')
    need(x['plan']['lanes']==y['plan']['lanes'][:2],'matched CPU lane mismatch')
    eligible=[r for r in (x,y) if r['sessions']<=max_sessions and (r['sessions']<<30)<=max_device_bytes]
    need(eligible,'matched no feasible session budget')
    selected=eligible[0]
    if len(eligible)==2 and y['wall_ns']*(100+min_gain_percent)<=x['wall_ns']*100:selected=y
    return dict(status='SCOPED_MATCHED_SESSION_PREFERENCE',scope='single matched diagnostic comparison; execution-wall only, no formal authority',
                source_sha256=x['workload']['source_sha256'],qindex=x['workload']['qindex'],frames=360,
                candidates=[{k:v for k,v in r.items() if k not in ('workload','planner')} for r in (x,y)],
                selected_sessions=selected['sessions'],selected_plan=selected['plan'],min_gain_percent=min_gain_percent,
                max_sessions=max_sessions,max_device_bytes=max_device_bytes,physical_admission=False,formal_authority=False)
