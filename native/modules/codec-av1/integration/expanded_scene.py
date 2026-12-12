"""Read-only scene boundary inventory for the pinned tuning source.

A sampled luma MAD is a conservative research signal, not an AV1
conformance or quality gate. No change to the frozen fixed-GOP contract.
"""
from hashlib import sha256
from schedule_portfolio import need
from expanded_source import SOURCE,SOURCE_SHA,FRAME

SAMPLE=64
THRESHOLD=32
CUT8='8140b19630eb6dc56b00346a1eddf1305991935948d019b2222ab92a791f6270'

def score(a,b):
    need(type(a) is bytes and type(b) is bytes and len(a)==len(b)>0,'scene sample domain')
    return sum(abs(x-y) for x,y in zip(a,b))

def plan(cuts):
    need(type(cuts) is list and all(type(i) is int and 0<i<360 for i in cuts) and cuts==sorted(set(cuts)),'scene boundary domain')
    keys=sorted(set([0,120,240]+cuts));ends=keys[1:]+[360]
    result=[dict(first=a,frames=b-a,scene_cut=a in cuts) for a,b in zip(keys,ends)]
    need(all(0<r['frames']<=120 for r in result) and sum(r['frames'] for r in result)==360,'scene plan extent')
    return result

def inspect():
    previous=None;whole=sha256();window=sha256();cuts=[]
    with SOURCE.open('rb') as f:
        for i in range(360):
            raw=f.read(FRAME);need(len(raw)==FRAME,'scene source extent')
            whole.update(raw);a=raw[:1920*1080:SAMPLE]
            if previous is not None:
                s=score(a,previous)
                if s>=THRESHOLD*len(a):cuts.append(dict(index=i,sum_abs=s,samples=len(a)))
            previous=a
            if 123<=i<131:window.update(raw)
        need(not f.read(1) and whole.hexdigest()==SOURCE_SHA and window.hexdigest()==CUT8,'scene source identity')
    return dict(source_sha256=SOURCE_SHA,threshold=THRESHOLD,sample_stride=SAMPLE,cuts=cuts,plan=plan([c['index'] for c in cuts]),cut8_sha256=CUT8,formal_authority=False)
