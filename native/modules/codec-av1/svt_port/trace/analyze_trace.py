#!/usr/bin/env python3
"""Validate bounded trace snapshots and summarize observed execution concurrency."""
import csv,struct,sys,collections,json,hashlib,statistics
from pathlib import Path
root=Path(sys.argv[1])
def quantile(a,p):
 a=sorted(a);return a[min(len(a)-1,int(p*(len(a)-1)))] if a else None
def take(f,n):
 b=f.read(n);assert len(b)==n,(f.name,n,len(b));return b
def read_bin(path,tag,rows):
 out=[];seen=set()
 with path.open('rb') as f:
  while b:=f.read(8):
   assert len(b)==8
   i=struct.unpack('<Q',b)[0];assert i in rows and i not in seen;seen.add(i)
   m=rows[i]
   if tag in ('me','pd'):
    h=struct.unpack('<17I',take(f,68));magic,version,site,ss,rs,raw,bw,bh,sw,sh,skip,sn,rn,xi,yi,x,y=h
    assert magic==0x4d453931 and version==1 and (site,bw,bh,ss,rs,raw,sw,sh,skip)==tuple(m[j] for j in (2,5,6,7,8,9,10,11,12))
    sad=struct.unpack('<Q',take(f,8))[0];assert sad==m[13] and x==(m[14]&0xffffffff) and y==(m[15]&0xffffffff)
    assert sn==(bh-1)*ss+bw+64 and rn==(sh-1)*raw+(bh-1)*rs+sw+bw-1+64
    s=take(f,sn);r=take(f,rn);out.append(dict(id=i,header=h,sad=sad,src=s,ref=r))
   else:
    h=struct.unpack('<27I',take(f,108));magic,version,n,e0,e1,tx,typ,plane,inter,fast,*_=h
    assert magic==0x54583931 and version==1 and (n,e0,e1,tx,typ,plane,fast)==tuple(m[j] for j in (4,5,6,7,8,9,10))
    assert 0<=e1<=e0<=n<=1024
    coeff=take(f,n*4);q0=take(f,n*4);d0=take(f,n*4);scan=struct.unpack('<'+'h'*n,take(f,n*2));assert sorted(scan)==list(range(n))
    dequant=take(f,4);iq=take(f,n);cost=take(f,h[24]);eobcost=take(f,h[25]);q1=take(f,n*4);d1=take(f,n*4)
    q_after=struct.unpack('<'+'i'*n,q1)
    assert not e1 or q_after[scan[e1-1]]!=0
    assert all(q_after[j]==0 for j in scan[e1:])
    out.append(dict(id=i,header=h,changed=(q0!=q1 or d0!=d1 or e0!=e1)))
 assert seen=={i for i,m in rows.items() if m[-1]==1}
 return out
def run():
 results={}
 for case in sorted(root.iterdir()):
  if not (case/'traces').is_dir():continue
  r={}
  for p in sorted((case/'traces').glob('*.csv')):
   tag=p.stem;rows={};total=None;threads=None
   for row in csv.reader(p.open()):
    if row[0]=='TOTAL':total,threads=map(int,row[1:]);continue
    v=tuple(map(int,row[1:]));assert v[0] not in rows;rows[v[0]]=v
   assert total is not None and len(rows)==min(total,500000) and set(rows)==set(range(len(rows)))
   events=[];bins=collections.Counter();shapes=collections.Counter();dur=[]
   for v in rows.values():
    t,e=(v[2],v[3]) if tag=='txb' else (v[3],v[4])
    assert t<=e;dur.append(e-t);events.extend([(t,1),(e,-1)]) if t<e else None
    bins[t//100000]+=1
    if tag=='txb':shapes[(v[4],v[7],v[8],v[9],v[10])]+=1
    else:shapes[(v[5],v[6],v[10],v[11],v[12])]+=1
   live=peak=0
   for _,d in sorted(events):live+=d;peak=max(peak,live)
   assert live==0
   snap=read_bin(p.with_suffix('.bin'),tag,rows)
   r[tag]=dict(total=total,metadata=len(rows),threads=threads,observed_peak_concurrent_native_calls=peak,p50_ns=quantile(dur,.5),p95_ns=quantile(dur,.95),p95_arrivals_per_nonempty_100us_bin=quantile(list(bins.values()),.95),max_arrivals_per_nonempty_100us_bin=max(bins.values(),default=0),top_shapes=[(list(k),n) for k,n in shapes.most_common(12)],snapshots=len(snap),snapshot_sha256=hashlib.sha256(p.with_suffix('.bin').read_bytes()).hexdigest())
   if tag=='txb':r[tag].update(changed_eob=sum(v[5]!=v[6] for v in rows.values()),fast_calls=sum(v[10] for v in rows.values()),snapshot_changed=sum(x['changed'] for x in snap))
  results[case.name]=r
 print(json.dumps(results,indent=2));(root/'trace_summary.json').write_text(json.dumps(results,indent=2)+'\n')
if __name__=='__main__':run()
