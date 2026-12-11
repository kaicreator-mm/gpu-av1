"""Read-only measured-cost proposal. No execution authority or extrapolation."""
from pathlib import Path
from schedule_portfolio import need,digest
from observed_session_cost import load
from stream_output import digest_file

def propose(costs,baseline):
    need(type(costs) in (list,tuple) and len(costs)==5 and all(type(x) is int and 0<x<900_000_000_000 for x in costs),'scene observed cost domain')
    need(len(baseline)==3 and all(len(v)>0 for v in baseline) and sorted(i for v in baseline for i in v)==list(range(5)),'scene placement extent')
    candidate=[[],[],[]];loads=[0,0,0]
    for i in sorted(range(5),key=lambda i:(-costs[i],i)):
        cpu=min(range(3),key=lambda j:(loads[j],j))
        candidate[cpu].append(i);loads[cpu]+=costs[i]
    candidate=[sorted(v) for v in candidate]
    old=[sum(costs[i] for i in lane) for lane in baseline]
    lower=max(max(costs),(sum(costs)+2)//3)
    # Avoid churn for a speculative small gain. The 5% threshold is a
    # research policy, not a new product/quality gate.
    improve=max(loads)*100<=max(old)*95
    return dict(baseline=[list(v) for v in baseline],baseline_lane_ns=old,candidate=candidate,candidate_lane_ns=loads,indivisible_lower_bound_ns=lower,selected=candidate if improve else [list(v) for v in baseline],change=improve,critical_window=max(range(5),key=lambda i:costs[i]),formal_authority=False,physical_admission=False)

def calibrate(manifest,root,report_pin,resource_pin):
    from scene_fast_pipeline import read_window
    from scene_fast_windows import inventory,LANES,binding,window
    from expanded_dual import config
    c=config(manifest);root=Path(root).resolve();d=root/'encoded'
    r=load(dict(path=str(d/'report.json'),sha256=report_pin));z=load(dict(path=str(root/'encode.resource.json'),sha256=resource_pin));x=r['context'];inv=inventory()
    need(r['frames']==360 and r['keys']==[w['first'] for w in inv['windows']] and r['dual_decoder_exact'] is True and r['product_qualified'] is False and x['inventory']==inv and x['binding']==binding(c) and x['manifest_id']==digest(c) and x['gpu_sessions']==3,'scene measured stream identity')
    need(z['status']=='SCOPED_RESOURCE_PASS' and z['exit_code']==0 and z['step']['scene_binding']==binding(c) and z['formal_authority'] is False,'scene measured resource identity')
    w=z['gpu_window'];need(w['peak_processes']==3 and w['budget']==[3,3<<30] and 0<w['peak_bytes']<=3<<30 and z['after']['swap_current']==0,'scene measured resource envelope')
    need(digest_file(root/'selected.ivf')==digest_file(d/'selected.ivf')==r['ivf_sha256'] and digest_file(d/'frames.jsonl')==r['ledger_sha256'],'scene measured assets')
    import json
    merged=[json.loads(l) for l in (d/'frames.jsonl').read_text().splitlines()]
    es=x['execution'];need(len(es)==5 and len(merged)==360,'scene measured extent')
    costs=[];parent=es[0]['parent']
    for i,e in enumerate(es):
        s=window(i);a,rows=read_window(c,d/f'window-{i:05d}',i,parent)
        need(a=={k:v for k,v in e.items() if k!='committed_ns'} and e['end_ns']<=e['committed_ns'],'scene measured worker clock')
        for j,l in enumerate(rows):
            m=merged[s['first']+j]
            need(m['index']==s['first']+j and all(m[k]==l[k] for k in ('key','bits','packet_sha256','recon_sha256')),'scene measured merge proof')
        costs.append(e['end_ns']-e['start_ns'])
    first=[es[v[0]] for v in LANES];need(max(a['start_ns'] for a in first)<min(a['end_ns'] for a in first),'scene measured physical overlap')
    for lane in LANES:
        need(all(es[a]['end_ns']<=es[b]['start_ns'] for a,b in zip(lane,lane[1:])),'scene measured lane order')
    need(x['wall_ns']>=max(a['committed_ns'] for a in es)-min(a['start_ns'] for a in es)>0,'scene measured wall')
    return dict(status='SCOPED_SCENE_COST_PROPOSAL',binding=binding(c),report_sha256=report_pin,resource_sha256=resource_pin,worker_ns=costs,observed_wall_ns=x['wall_ns'],**propose(costs,LANES))

if __name__=='__main__':
    import argparse,json
    p=argparse.ArgumentParser()
    p.add_argument('--manifest',type=Path,required=True);p.add_argument('--root',type=Path,required=True)
    p.add_argument('--report-pin',required=True);p.add_argument('--resource-pin',required=True);a=p.parse_args()
    print(json.dumps(calibrate(a.manifest,a.root,a.report_pin,a.resource_pin),sort_keys=True))
