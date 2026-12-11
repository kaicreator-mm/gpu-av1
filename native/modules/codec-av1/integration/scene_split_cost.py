"""Bounded split proposal from sealed source-specific work counters.
Not an execution plan: a new key must first pass physical qualification.
"""
import itertools,json
from hashlib import sha256
from schedule_portfolio import need
from stream_output import digest_file
from scene_dc36_windows import BASE_REPORT,DC_REPORT,ROOT,DC_LEDGER
from scene_fast_windows import window,open_window,LANES
from expanded_source import FRAME

KEY_OVERHEAD_NS=12_000_000_000
OFFSETS=(32,48,64,80)

def place(costs):
    need(len(costs)==6 and all(type(c) is int and c>0 for c in costs),'split cost domain')
    best=None
    for rest in itertools.product(range(3),repeat=5):
        a=(0,)+rest
        if set(a)!={0,1,2}:continue
        loads=[sum(c for c,l in zip(costs,a) if l==j) for j in range(3)]
        z=(max(loads),sum(x*x for x in loads),a)
        if best is None or z<best[0]:best=(z,loads)
    a=best[0][2]
    return dict(lanes=[[i for i,j in enumerate(a) if j==k] for k in range(3)],loads_ns=best[1],critical_ns=best[0][0])

def propose(costs,weights,key_samples):
    need(len(costs)==5 and all(type(c) is int and c>0 for c in costs),'split baseline cost')
    need(len(weights)==117 and all(type(w) is int and w>0 for w in weights),'split work extent')
    need(set(key_samples)==set(OFFSETS) and all(type(v) is int and v>=0 for v in key_samples.values()),'split key sample')
    old=max(sum(costs[i] for i in lane) for lane in LANES)
    total=sum(weights);options=[]
    for off in OFFSETS:
        # Preserve total observed cost, then charge a separate key+startup
        # overhead; no speculative speedup from DC gate or GPU contention.
        a=costs[2]*sum(weights[:off])//total
        b=costs[2]-a+KEY_OVERHEAD_NS
        q=place([costs[0],costs[1],a,b,costs[3],costs[4]])
        options.append(dict(split_frame=123+off,offset=off,first_frames=off,second_frames=117-off,key_gradient=key_samples[off],predicted=q))
    options.sort(key=lambda q:(q['predicted']['critical_ns'],q['key_gradient'],q['offset']))
    best=options[0];improve=best['predicted']['critical_ns']*100<=old*90
    return dict(baseline_critical_ns=old,key_overhead_ns=KEY_OVERHEAD_NS,options=options,selected=best if improve else None,formal_authority=False,physical_admission=False)

def inspect():
    p=ROOT/'scene-fast360/encoded/report.json';d=ROOT/'scene-fast-dc-full/encoded/report.json';l=d.with_name('frames.jsonl')
    need(digest_file(p)==BASE_REPORT and digest_file(d)==DC_REPORT and digest_file(l)==DC_LEDGER,'split evidence pin')
    base=json.loads(p.read_text());dc=json.loads(d.read_text());x=dc['context'];s=window(2)
    need(base['frames']==360 and base['dual_decoder_exact'] is True and dc['frames']==117 and dc['dual_decoder_exact'] is True and x['scene_window']==s and dc['ledger_sha256']==DC_LEDGER,'split source evidence')
    costs=[e['end_ns']-e['start_ns'] for e in base['context']['execution']]
    rows=x['dc_search'];need(len(rows)==116 and all(z['index']==i for i,z in enumerate(rows,1)),'split counter index')
    # Proxy includes all DC anchors plus retained AC score candidates;
    # not actual per-frame elapsed time.
    weights=[7290*2]+[z['calls']+z['retained_tickets'] for z in rows]
    samples={};hashes={};h=sha256()
    with open_window(s) as f:
        for i in range(117):
            raw=f.read(FRAME);need(len(raw)==FRAME,'split source extent');h.update(raw)
            if i in OFFSETS:
                y=raw[:1920*1080];samples[i]=sum(abs(y[j]-y[j+1])+abs(y[j]-y[j+1920]) for j in range(0,1920*1079,64) if j%1920<1919)
                hashes[str(123+i)]=sha256(raw).hexdigest()
    need(h.hexdigest()==s['segment_sha256'],'split source hash')
    return dict(status='SCOPED_SPLIT_PROPOSAL',base_report=BASE_REPORT,dc_report=DC_REPORT,source_window=s,observed_worker_ns=costs,work_proxy='DC anchors + retained AC tickets',key_source_sha256=hashes,**propose(costs,weights,samples))

if __name__=='__main__':print(json.dumps(inspect(),sort_keys=True))
