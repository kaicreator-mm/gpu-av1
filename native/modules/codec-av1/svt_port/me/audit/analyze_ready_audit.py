"""Measure observed native-ready interval overlap; not a legal cross-owner batch."""
import csv
from collections import Counter, defaultdict
import json
import sys

def analyze(path):
    rows=[]
    with open(path,newline='') as f:
        for raw in csv.DictReader(f):
            r={k:int(v) for k,v in raw.items()}
            if not (0<r['jobs']<=16 and 0<=r['large_jobs']<=r['jobs'] and r['end']>=r['begin']):
                raise ValueError('invalid group')
            rows.append(r)
    if not rows: raise ValueError('empty audit')
    def peak(key,weight):
        # Half-open measured CPU service intervals. No cross-owner admission.
        events=defaultdict(list)
        for r in rows:
            if r['end']==r['begin']:continue
            w=r[weight]
            if w:
                events[key(r)].extend(((r['begin'],w),(r['end'],-w)))
        high=0
        for es in events.values():
            n=0
            for _,d in sorted(es):
                n+=d
                if n<0:raise ValueError('unmatched interval')
                high=max(high,n)
            if n:raise ValueError('unclosed interval')
        return high
    complete=[r for r in rows if r['scope'] and r['src_desc'] and r['ref_desc'] and r['src_bytes'] and r['ref_bytes']]
    if len(complete)!=len(rows):raise ValueError('missing native owner or arena identity')
    pair=lambda r:(r['picture'],r['src_picture'],r['ref_picture'],r['src_desc'],r['ref_desc'],r['scale'])
    return dict(groups=len(rows),jobs=sum(r['jobs'] for r in rows),large_jobs=sum(r['large_jobs'] for r in rows),
                group_size_hist=dict(Counter(r['jobs'] for r in rows)),large_group_hist=dict(Counter(r['large_jobs'] for r in rows)),
                scales=dict(Counter(r['scale'] for r in rows)),references=dict(Counter(r['list'] for r in rows)),
                scopes=len({r['scope'] for r in rows}),arena_pairs=len({pair(r) for r in rows}),
                max_jobs_same_scope=peak(lambda r:r['scope'],'jobs'),
                observed_peak_jobs_all=peak(lambda r:0,'jobs'),observed_peak_jobs_same_arena_pair=peak(pair,'jobs'),
                observed_peak_large_jobs_same_arena_pair=peak(pair,'large_jobs'))
if __name__=='__main__':
    print(json.dumps({p:analyze(p) for p in sys.argv[1:]},indent=2,sort_keys=True))
