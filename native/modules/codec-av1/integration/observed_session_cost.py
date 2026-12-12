"""Offline same-workload diagnostic cost calibration for the neutral planner.

Does not grant GPU admission, extrapolate across session counts, or claim
formal timing. All lanes receive the measured worst worker cost plus the
explicit integer percentage reserve.
"""
from pathlib import Path
import json
from schedule_portfolio import need,digest
from stream_output import digest_file
from gop_placement import GOP_DEADLINE_NS

def load(pin):
    need(set(pin)=={'path','sha256'},'cost evidence pin fields')
    p=Path(pin['path'])
    need(p.is_absolute() and p.resolve()==p and digest_file(p)==pin['sha256'],'cost evidence pin drift')
    return json.loads(p.read_text())

def calibrate(manifest_pin,report_pin,resource_pin,*,reserve_percent=25):
    m=load(manifest_pin);r=load(report_pin);z=load(resource_pin);c=r['context']
    n=m.get('gpu_sessions',1)
    need(type(n) is int and n in (2,3) and m['frames']==120*n and m['gop']==120 and m.get('stream_ordered_io') is True,'cost calibration scope')
    need(type(reserve_percent) is int and 0<=reserve_percent<=100,'cost reserve bound')
    need(r['dual_decoder_exact'] is True and r['product_qualified'] is False and r['frames']==m['frames'] and r['keys']==list(range(0,m['frames'],120)),'cost completed stream')
    need(c['cli_manifest_id']==digest(m) and c['source_sha256']==m['source_sha256'] and c['qindex']==m['qindex'] and c['gop']==120 and c['gpu_sessions']==n and c['peak_inflight_gops']==n,'cost workload identity')
    need(z['status']=='SCOPED_RESOURCE_PASS' and z['exit_code']==0 and z['formal_authority'] is False and z['step']['cli_manifest_id']==digest(m),'cost resource identity')
    w=z['gpu_window'];need(w['peak_processes']==n and w['budget']==[n,n<<30] and 0<w['peak_bytes']<=n<<30,'cost observed GPU concurrency')
    plan=c['plan'];need(plan['placements']==list(range(n)) and len(plan['lanes'])==n,'cost lane identity')
    inv=c['input_lineage']['gop_placement']['lane_inventory'];need(len(inv)==n and all(l['route']=='rolling-motion' and l['cpu']==plan['lanes'][i]['cpu'] for i,l in enumerate(inv)),'cost lane inventory')
    steps=c['execution'];need(len(steps)==n,'cost execution count')
    elapsed=[]
    for i,s in enumerate(steps):
        need(s['gop']==s['lane']==i and type(s['start_ns']) is int and type(s['end_ns']) is int and 0<s['start_ns']<s['end_ns']<=s['committed_ns'],'cost execution clock')
        elapsed.append(s['end_ns']-s['start_ns'])
    need(max(s['start_ns'] for s in steps)<min(s['end_ns'] for s in steps),'cost overlapping execution')
    cost=(max(elapsed)*(100+reserve_percent)+99)//100
    need(0<cost<GOP_DEADLINE_NS,'cost reserve exceeds worker deadline')
    lanes=[dict(l,cost_ns=[cost]) for l in inv]
    return dict(schema='gpu-av1.d01.conservative-long-lanes.v1',lanes=lanes),dict(
        status='SCOPED_COST_CALIBRATION',scope='same manifest workload and session count only; one observed run; no cross-scope selection',
        manifest=manifest_pin,report=report_pin,resource=resource_pin,sessions=n,source_sha256=m['source_sha256'],qindex=m['qindex'],
        worker_ns=elapsed,reserve_percent=reserve_percent,conservative_cost_ns=cost,formal_authority=False)
