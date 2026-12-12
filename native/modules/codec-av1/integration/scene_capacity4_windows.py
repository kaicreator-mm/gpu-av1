"""Explicit four-core experiment; replay the completed split stream exactly."""
import itertools,json,os,re
from contextlib import contextmanager
from functools import lru_cache
from schedule_portfolio import need,digest
from stream_output import digest_file
from expanded_source import SOURCE,SOURCE_SHA,FRAME,Slice
from scene_split_windows import window as previous_window,inventory as previous_inventory,binding as previous_binding
from scene_dc36_windows import ROOT,ANCHOR,ANCHOR_PIN

BASE=ROOT.parent/'d01-split155-80e2535/split155-360'

def choose_layout(cost):
    need(len(cost)==6 and all(type(v) is int and 0<v<900_000_000_000 for v in cost),'capacity cost domain')
    best=None
    for tail in itertools.product(range(4),repeat=5):
        a=(0,)+tail
        if set(a)!=set(range(4)):continue
        loads=[sum(c for c,k in zip(cost,a) if k==j) for j in range(4)]
        key=(max(loads),sum(v*v for v in loads),a)
        if best is None or key<best[0]:best=(key,loads)
    a=best[0][2]
    return tuple(tuple(sorted((i for i,k in enumerate(a) if k==j),key=lambda i:(-cost[i],i))) for j in range(4))

def pins():
    p=os.environ.get('R5_D01_CAPACITY4_REFERENCE','').split(':')
    need(len(p)==2 and all(re.fullmatch('[0-9a-f]{64}',v) for v in p),'explicit four-core reference pins')
    return tuple(p)

def reference():
    rp,zp=pins();d=BASE/'encoded';r=d/'report.json';z=BASE/'encode.resource.json'
    need(digest_file(r)==rp and digest_file(z)==zp,'capacity reference pins')
    r=json.loads(r.read_text());z=json.loads(z.read_text());x=r['context'];g=z['gpu_window']
    need(r['frames']==360 and r['keys']==[0,120,123,155,240,248] and r['dual_decoder_exact'] is True and r['product_qualified'] is False and x['gpu_sessions']==3 and len(x['execution'])==6,'capacity reference stream')
    need(z['status']=='SCOPED_RESOURCE_PASS' and z['exit_code']==0 and z['step']['scene_binding']==x['binding'] and g['peak_processes']==3 and g['budget']==[3,3<<30] and z['after']['swap_current']==0,'capacity reference resources')
    need(digest_file(BASE/'selected.ivf')==r['ivf_sha256'] and digest_file(d/'frames.jsonl')==r['ledger_sha256'],'capacity reference assets')
    return r

@lru_cache(maxsize=2)
def _layout(p):
    need(p==pins(),'capacity layout pin drift')
    r=reference();return choose_layout([e['end_ns']-e['start_ns'] for e in r['context']['execution']])

def layout():return _layout(pins())

def window(i):
    s=previous_window(i)
    return dict(s,cpu=next(j for j,v in enumerate(layout()) if i in v),capacity_scope=4)

def prefix(i):
    s=previous_window(i);r=reference();e=r['context']['execution'][i];d=BASE/'encoded'/f'window-{i:05d}'/'encoded'
    need(e['window']==s and digest_file(d/'report.json')==e['report_sha256'],'capacity local report pin')
    q=json.loads((d/'report.json').read_text());l=d/'frames.jsonl'
    need(q['frames']==s['frames'] and q['dual_decoder_exact'] is True and q['product_qualified'] is False and q['context']['scene_window']==s and q['ledger_sha256']==digest_file(l),'capacity local proof')
    rows=[json.loads(a) for a in l.read_text().splitlines()]
    need(len(rows)==s['frames'] and all(a['index']==j and a['key']==(j==0) for j,a in enumerate(rows)),'capacity exact rows')
    return rows

def inventory():
    base=previous_inventory();r=reference()
    need(r['context']['inventory']==base,'capacity source inventory')
    merged=[json.loads(a) for a in (BASE/'encoded/frames.jsonl').read_text().splitlines()]
    need(len(merged)==360,'capacity merged extent')
    for i in range(6):
        s=window(i)
        for j,v in enumerate(prefix(i)):
            a=merged[s['first']+j]
            need(a['index']==s['first']+j and all(a[k]==v[k] for k in ('key','bits','packet_sha256','recon_sha256')),'capacity merged reference')
    return dict(base,windows=[window(i) for i in range(6)],lanes=[list(v) for v in layout()],capacity_reference=list(pins()))

@contextmanager
def open_window(s):
    need(s==window(s['ordinal']) and SOURCE.resolve()==SOURCE and SOURCE.stat().st_size==360*FRAME,'capacity source binding')
    with SOURCE.open('rb') as f:
        stream=Slice(f,s);yield stream
        need(stream.left==0,'capacity source incomplete')

def binding(c):
    r=reference();need(r['context']['binding']==previous_binding(c),'capacity manifest identity')
    return digest(dict(manifest_id=digest(c),reference=pins(),layout=layout(),windows=[window(i) for i in range(6)],anchor=ANCHOR_PIN))
