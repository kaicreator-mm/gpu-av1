"""E03 measured matrix audit; actual event intervals, not a claim of SM occupancy."""
import json,statistics,itertools,re,hashlib,sys
from pathlib import Path
def require(ok,msg):
    if not ok:raise RuntimeError(msg)
def merge(intervals):
    out=[]
    for a,b in sorted(intervals):
        if b<a:raise ValueError('reversed event')
        if out and a<=out[-1][1]:out[-1]=(out[-1][0],max(out[-1][1],b))
        else:out.append((a,b))
    return out
def length(intervals):return sum(b-a for a,b in intervals)
def intersect(a,b):return sum(max(0,min(y,v)-max(x,u)) for x,y in a for u,v in b)
def diag(r):
    tl=r['timeline']
    # Intervals are measured on a common CUDA anchor. Cross-stream overlap of these intervals
    # is evidence of concurrent device-side command windows, not hardware counter utilization.
    h=merge([(t[0],t[1]) for t in tl]);k=merge([(t[2],t[3]) for t in tl]);d=merge([(t[4],t[5]) for t in tl])
    c=merge(h+d)
    return dict(copy_kernel_ms=intersect(c,k),kernel_union_ms=length(k),copy_union_ms=length(c),span_ms=max(t[-1] for t in tl)-min(t[0] for t in tl),
                h2d_d2h_ms=intersect(h,d))
def validate(r,c,q,n,mode,rep):
    require((r['contexts'],r['requests'],r['block'],r['mode'],r['repeat'])==(c,q,n,mode,rep),'identity')
    require(r['candidates']==c*4*q*128 and r['batches']==4*c and r['bytes']==r['candidates']*80,'count/bytes')
    require(r['launches']==len(r['timeline']) and r['launches']==(4 if mode==2 else c*4),'launch count')
    require(r['explicit_device']+r['scratch']<=128*1024*1024 and r['pinned']<=128*1024*1024,'device budget')
    pub=r['publication'];require(len(pub)==4*c,'publish count')
    for i in range(c):require([p[1] for p in pub if p[0]==i]==[0,1,2,3],'context order')
    require(all(len(p)==6 and p[2]==1 and 0<=p[3]<(1 if mode==0 else 2) and 1<=p[4]<=r['launches'] and p[5].isdigit() for p in pub),'publication identity')
    require(sorted(set(p[4] for p in pub))==list(range(1,r['launches']+1)),'ticket coverage')
    require(all(p[4]<=v[4] for p,v in zip(pub,pub[1:])),'publication order')
    require(all(len(t)==6 and all(a<=b+1e-4 for a,b in zip(t,t[1:])) for t in r['timeline']),'event ordering')
    require(r['wall_ms']>=r['setup_ms']+r['cleanup_ms']-.002,'wall')
def main():
    folder=Path(sys.argv[1]);summary=[];all_rows=[];manifest=[]
    for c,q,n in itertools.product((1,2,4,8),(8,32,128),(16,64)):
        p=folder/f'p-{c}-{q}-{n}.log';t=p.with_suffix('.time')
        lines=p.read_text().splitlines();require(len(lines)==10 and lines[-1]=='E03_MATRIX_PASS','terminal')
        rows=[json.loads(x) for x in lines[:-1]]
        rss=int(re.search(r'Maximum resident set size \(kbytes\):\s*(\d+)',t.read_text())[1]);require(rss<=2*1024*1024,'host RSS bound')
        require('Exit status: 0' in t.read_text(),'process exit')
        reference={(p[0],p[1]):p[5] for p in rows[0]['publication']}
        for (mode,rep),r in zip(itertools.product(range(3),range(3)),rows):
            validate(r,c,q,n,mode,rep)
            require(r['checksum']==rows[0]['checksum'] and {(p[0],p[1]):p[5] for p in r['publication']}==reference,'exact cross-mode digests')
            d=diag(r);r.update(d);all_rows.append(r)
        med={}
        for mode in range(3):
            rr=[r for r in rows if r['mode']==mode]
            core=[r['wall_ms']-r['setup_ms']-r['cleanup_ms'] for r in rr]
            med[str(mode)]=dict(wall_ms=statistics.median(r['wall_ms'] for r in rr),
                active_ms=statistics.median(core),p95_ms=statistics.median(r['p95_ms'] for r in rr),
                copy_kernel_ms=statistics.median(r['copy_kernel_ms'] for r in rr),
                kernel_union_ms=statistics.median(r['kernel_union_ms'] for r in rr),
                span_ms=statistics.median(r['span_ms'] for r in rr),launches=rr[0]['launches'])
        s=dict(contexts=c,requests=q,block=n,candidates=rows[0]['candidates'],max_rss_kib=rss,
               max_device_scratch=max(r['explicit_device']+r['scratch'] for r in rows),max_pinned=max(r['pinned'] for r in rows),mode=med)
        summary.append(s)
        for f in (p,t):manifest.append(hashlib.sha256(f.read_bytes()).hexdigest()+'  '+f.name)
    require(len(summary)==24 and len(all_rows)==216,'matrix completeness')
    final=dict(matrices=24,measured_rows=216,measured_candidates=sum(r['candidates'] for r in all_rows),
        measured_launches=sum(r['launches'] for r in all_rows),measured_batches=sum(r['batches'] for r in all_rows),
        max_rss_kib=max(s['max_rss_kib'] for s in summary),max_device_scratch=max(s['max_device_scratch'] for s in summary),
        max_pinned=max(s['max_pinned'] for s in summary),
        positive_copy_kernel_overlap_by_mode={str(i):sum(r['copy_kernel_ms']>0.0001 for r in all_rows if r['mode']==i) for i in range(3)},
        max_copy_kernel_ms_by_mode={str(i):max(r['copy_kernel_ms'] for r in all_rows if r['mode']==i) for i in range(3)},summary=summary)
    (folder/'summary.json').write_text(json.dumps(final,indent=2,sort_keys=True)+'\n')
    (folder/'raw-sha256.txt').write_text('\n'.join(manifest)+'\n')
    print(json.dumps({k:v for k,v in final.items() if k!='summary'},sort_keys=True))
    print('LARGEST',json.dumps(summary[-1],sort_keys=True))
    print('E03_FULL_MATRIX_AUDIT_PASS')
if __name__=='__main__':main()
