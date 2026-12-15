#!/usr/bin/env python3
"""Analyze observed SVT segment and logical reference lifetimes, not GPU-ready proof."""
from pathlib import Path
from collections import defaultdict,Counter
import csv,json,sys
def stats(a):
 if not a:return dict(n=0)
 a=sorted(a);return dict(n=len(a),p50=a[(len(a)-1)//2],p95=a[int((len(a)-1)*.95)],max=a[-1],sum=sum(a))
def load(p):
 data=[];total=None
 for row in csv.reader(p.open()):
  if row[0]=='TOTAL':total=int(row[1]);continue
  assert len(row)==9
  data.append((row[0],*map(int,row[1:])))
 assert total is not None and total==len(data) and {x[1] for x in data}==set(range(total)),p
 return sorted(data,key=lambda x:(x[2],x[1]))
def groups(rows,event,key):
 d=defaultdict(list)
 for x in rows:
  if x[0]==event:d[key(x)].append(x)
 return d
def match(a,b):
 pairs=[];unmatched_a=unmatched_b=0;negative=0
 for k in a.keys()|b.keys():
  l=a.get(k,[]);r=b.get(k,[])
  unmatched_a+=max(0,len(l)-len(r));unmatched_b+=max(0,len(r)-len(l))
  for x,y in zip(l,r):
   if y[2]<x[2]:negative+=1
   else:pairs.append((x,y))
 return pairs,dict(unmatched_start=unmatched_a,unmatched_end=unmatched_b,negative=negative)
def peak(intervals):
 events=sorted([(t,d) for a,b in intervals if a<b for t,d in [(a,1),(b,-1)]])
 cur=mx=0
 for t,d in events:
  cur+=d;mx=max(mx,cur)
 assert cur==0
 return mx
out={}
for case in sorted(Path(sys.argv[1]).iterdir()):
 if not case.is_dir():continue
 pd,me,ref,sb,tx=[load(case/(name+'.csv')) for name in ['pd_stage','me_stage','ref_stage','sb_stage','txb_owner']]
 key=lambda x:tuple(x[3:6]);rk=lambda x:tuple(x[3:7])
 q,qu=match(groups(pd,'POST',key),groups(me,'GET',key))
 service,su=match(groups(me,'GET',key),groups(me,'RELEASE_INPUT',key))
 ownership,ou=match(groups(pd,'REF_ACQUIRE',rk),groups(ref,'REF_RELEASE',rk))
 owners=defaultdict(list)
 for a,b in ownership:owners[rk(a)].append((a[2],b[2]))
 uses=Counter();outside=Counter()
 for x in sb:
  if x[0]=='REF_USE':
   typ=x[8];uses[typ]+=1
   if not any(a<=x[2]<=b for a,b in owners[rk(x)]):outside[typ]+=1
 phases={}
 for event in ('HME','FULLPEL'):
  arr=[x for x in sb if x[0]==event];assert all(x[2]>=x[6] for x in arr)
  bytype={}
  for typ in sorted({x[5] for x in arr}):
   v=[x for x in arr if x[5]==typ];bytype[typ]=dict(duration_ns=stats([x[2]-x[6] for x in v]),peak_active=peak([(x[6],x[2]) for x in v]),unique_picture_sb=len({(x[3],x[4]) for x in v}))
  phases[event]=bytype
 bytask={}
 for typ in sorted({x[0][5] for x in q}):
  v=[(a,b) for a,b in q if a[5]==typ];w=[(a,b) for a,b in service if a[5]==typ]
  bytask[typ]=dict(post_to_get_ns=stats([b[2]-a[2] for a,b in v]),observed_queue_peak=peak([(a[2],b[2]) for a,b in v]),consumer_wait_ns=stats([b[2]-b[6] for a,b in v]),get_to_release_ns=stats([b[2]-a[2] for a,b in w]),peak_active=peak([(a[2],b[2]) for a,b in w]))
 txg=Counter((x[3],x[4]) for x in tx)
 out[case.name]=dict(queue_matching=qu,service_matching=su,queue=bytask,reference_matching=ou,reference_hold_ns=stats([b[2]-a[2] for a,b in ownership]),reference_use_by_me_type=dict(uses),reference_use_outside_matching_pa_hold_by_type=dict(outside),phases=phases,txb_calls=len(tx),txb_picture_sb_owners=len(txg),txb_calls_per_owner=stats(list(txg.values())),txb_encode_pass=Counter(x[8] for x in tx))
print(json.dumps(out,indent=2))
(Path(sys.argv[1])/'stage_summary.json').write_text(json.dumps(out,indent=2)+'\n')
