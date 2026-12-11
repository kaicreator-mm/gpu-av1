"""Offline exact-workload concurrency accounting for expanded32.

Replicated workload evidence calibrates only the replicated workload.
Distinct GOP evidence retains each actual segment identity and elapsed cost.
No evidence here authorizes execution or extrapolates across session counts.
"""
import json
from pathlib import Path
from schedule_portfolio import need,digest
from stream_output import digest_file
from expanded_executor import verify_receipt,verify_segment_receipt
from expanded_dual import config,read_exact,exact_rows,BASE_REPORT
from expanded_source import SOURCE_SHA,HASHES,segment
from expanded_compare import read_completed
from observed_session_cost import load

def reserve(elapsed,percent):
    need(type(elapsed) is int and 0<elapsed<900_000_000_000 and type(percent) is int and 0<=percent<=100,'expanded bounded cost')
    return (elapsed*(100+percent)+99)//100

def calibrate(manifest,baseline,root,*,report_pin,resource_pin,reserve_percent=25):
    need(type(reserve_percent) is int and 0<=reserve_percent<=100,'expanded cost reserve')
    c=config(manifest);root=Path(root)
    r=load(dict(path=str((root/'encoded/report.json').resolve()),sha256=report_pin))
    z=load(dict(path=str((root/'encode.resource.json').resolve()),sha256=resource_pin))
    x=r['context'];n=x['gpu_sessions'];frames=120*n
    need(type(n) is int and n in (2,3) and r['frames']==frames and r['keys']==list(range(0,frames,120)) and r['dual_decoder_exact'] is True and r['product_qualified'] is False,'expanded cost completed stream')
    plan=x['plan'];need(plan==dict(lanes=[dict(cpu=i,route='rolling-motion') for i in range(n)],placements=list(range(n))) and x['plan_id']==digest(plan),'expanded cost placement')
    need(x['cli_manifest_id']==digest(c) and x['qindex']==8 and x['gop']==120 and x['formal_authority'] is False and x['peak_inflight_gops']==n,'expanded cost manifest')
    distinct=n==3
    expected=SOURCE_SHA if distinct else c['source_sha256']
    need(x['source_sha256']==expected,'expanded cost source scope')
    if distinct:
        need(x['inventory']['segments']==[segment(i) for i in range(n)] and x['inventory']['source_sha256']==SOURCE_SHA,'expanded cost segment inventory')
    need(z['status']=='SCOPED_RESOURCE_PASS' and z['exit_code']==0 and z['formal_authority'] is False and z['step']['cli_manifest_id']==digest(c),'expanded cost resource')
    w=z['gpu_window'];need(w['budget']==[n,n<<30] and w['peak_processes']==n and 0<w['peak_bytes']<=n<<30,'expanded cost actual GPU envelope')
    need(z['after']['swap_current']==0 and all(z['after']['events'][k]==0 for k in ('max','oom','oom_kill')),'expanded cost memory envelope')
    need(digest_file(root/'selected.ivf')==digest_file(root/'encoded/selected.ivf')==r['ivf_sha256'] and digest_file(root/'encoded/frames.jsonl')==r['ledger_sha256'],'expanded cost final assets')
    b,reference=read_exact(baseline,BASE_REPORT)
    rows=[json.loads(l) for l in (root/'encoded/frames.jsonl').read_text().splitlines()]
    need(len(rows)==frames and len(x['execution'])==n,'expanded cost extent')
    steps=[]
    for i,e in enumerate(x['execution']):
        need(e['cpu']==i and e['manifest_id']==digest(c) and 0<e['start_ns']<e['end_ns']<=e['committed_ns'],'expanded cost worker clock')
        path=root/'encoded'/f'gop-{i:05d}'/'encoded'
        h=HASHES[i] if distinct else c['source_sha256']
        report,local,_=read_completed(path,e['report_sha256'],expected_source=h)
        lp=dict(lanes=[plan['lanes'][i]],placements=[0])
        if distinct:
            need(e['segment']==segment(i),'expanded cost segment clock binding')
            verify_segment_receipt(report,c,lp,segment(i))
        else:verify_receipt(report,c,lp)
        if not distinct or i==0:exact_rows(reference,local)
        for j,a in enumerate(local):
            b_row=rows[120*i+j]
            need(b_row['index']==120*i+j and b_row['key']==(j==0) and all(b_row[k]==a[k] for k in ('bits','packet_sha256','recon_sha256')),'expanded cost ordered merge proof')
        elapsed=e['end_ns']-e['start_ns']
        need(elapsed<900_000_000_000,'expanded cost worker deadline')
        steps.append(dict(gop=i,cpu=i,source_sha256=h,worker_ns=elapsed,compute_ns=report['context']['wall_ns'],conservative_ns=reserve(elapsed,reserve_percent),report_sha256=e['report_sha256']))
    overlap=min(e['end_ns'] for e in x['execution'])-max(e['start_ns'] for e in x['execution'])
    wall=x['wall_ns'];need(overlap>0 and wall>=max(e['committed_ns'] for e in x['execution'])-min(e['start_ns'] for e in x['execution'])>0,'expanded cost observed overlap')
    result=dict(status='SCOPED_EXPANDED_COST_CALIBRATION',workload='distinct360' if distinct else 'replicated240',manifest_id=digest(c),source_sha256=expected,sessions=n,frames=frames,wall_ns=wall,fps=frames*1e9/wall,overlap_ns=overlap,peak_gpu_bytes=w['peak_bytes'],reserve_percent=reserve_percent,workers=steps,all_within_deadline=all(e['conservative_ns']<900_000_000_000 for e in steps),report_sha256=report_pin,resource_sha256=resource_pin,formal_authority=False,physical_admission=False)
    if not distinct:
        result.update(historical_serial_compute_ns=2*b['context']['wall_ns'],historical_diagnostic_speedup=2*b['context']['wall_ns']/wall)
    return result

def main():
    import argparse
    p=argparse.ArgumentParser()
    for k in ('manifest','baseline','root'):p.add_argument('--'+k,type=Path,required=True)
    for k in ('report-pin','resource-pin'):p.add_argument('--'+k,required=True)
    a=p.parse_args()
    print(json.dumps(calibrate(a.manifest,a.baseline,a.root,report_pin=a.report_pin,resource_pin=a.resource_pin),sort_keys=True))
if __name__=='__main__':main()
