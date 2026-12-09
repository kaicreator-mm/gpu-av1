import pathlib,sys,subprocess as s,json,hashlib,time,threading,statistics
r,p,o,alg,cubin=map(pathlib.Path,sys.argv[1:])
original=json.loads((p/'observations.json').read_text())
arms=['cpu','audit','experiment']
def sha(f):
 with f.open('rb') as x:return hashlib.file_digest(x,'sha256').hexdigest()
def gpu():
 m,u=map(int,s.check_output(['taskset','-c','7','nvidia-smi','--query-gpu=memory.used,utilization.gpu','--format=csv,noheader,nounits'],text=True,timeout=5).strip().split(','))
 return m,u
def idle():
 assert gpu()[0]==0 and not s.check_output(['nvidia-smi','--query-compute-apps=pid','--format=csv,noheader,nounits'],text=True,timeout=5).strip()
def run(name,args,monitor=True):
 samples=[];errors=[];stop=threading.Event()
 def sample():
  try:
   while not stop.is_set():
    m,u=gpu();samples.append([time.monotonic_ns()-start,m,u])
    if m>1056:raise RuntimeError('gpu memory envelope')
    stop.wait(.05)
  except Exception as e:errors.append(str(e))
 if monitor:idle()
 with (r/(name+'.log')).open('w') as out,(r/(name+'.err')).open('w') as err:
  start=time.monotonic_ns()
  z=s.Popen(['/usr/bin/time','-v','taskset','-c','0']+list(map(str,args)),stdout=out,stderr=err)
  thread=threading.Thread(target=sample) if monitor else None
  if thread:thread.start()
  try:rc=z.wait(timeout=90);elapsed=time.monotonic_ns()-start
  finally:
   if z.poll() is None:z.kill();z.wait()
   stop.set()
   if thread:thread.join()
 assert rc==0,(name,(r/(name+'.err')).read_text()[-2000:])
 assert not errors,errors
 rss=int(next(a for a in (r/(name+'.err')).read_text().splitlines() if 'Maximum resident set size' in a).rsplit(':',1)[1]);assert rss<=256*1024
 if monitor:
  idle();assert samples
  (r/(name+'.gpu.json')).write_text(json.dumps(samples)+'\n')
 return elapsed,rss,samples
def outputs(old,name):
 tag=old['tag']; hashes={}
 for ext in ('ivf','yuv','ledger','proposals','tile'):
  expected=p/(tag+'-session'+('-f1' if ext in ('ledger','proposals','tile') else '')+'.'+ext)
  actual=r/(name+'.'+ext)
  assert actual.read_bytes()==expected.read_bytes(),(name,ext)
  hashes[ext]=sha(actual)
 for ext in ('ledger','proposals','tile'):
  actual=r/(name+'-key.'+ext)
  assert actual.read_bytes()==(p/(tag+'-session-f0.'+ext)).read_bytes(),(name,ext)
  hashes['key-'+ext]=sha(actual)
 return hashes
rows=[]
for old in original:
 tag=old['tag'];w,h=old['geometry'];src=pathlib.Path('/home/cc/build/hw-r5-h2-positive.hprlOl/small.yuv') if tag=='small' else p/(tag+'-source.yuv')
 assert sha(src)==old['source_sha256']
 sb=old['frames'][1]['sb']
 for block in range(3):
  for arm in arms[block:]+arms[:block]:
   name=f'{tag}-{block}-{arm}'
   args=[o/('ip_cpu_physical_real' if arm=='cpu' else 'ip_mixed_physical_real'),alg,src,w,h,r/name]
   if arm!='cpu':args.append(cubin)
   if arm=='experiment':args.append('paired-experiment')
   elapsed,rss,samples=run(name,args)
   x=[json.loads(a) for a in (r/(name+'.log')).read_text().splitlines()];a=x[0]
   assert a['normative_rd_commits']==sb and a['payload_peak_live']<=2 and a['payload_created']==a['payload_retired']==sb
   if arm=='cpu':
    assert a['physical_tasks']==3*sb and a['physical_proofs']==5*sb and max(v[1] for v in samples)==0
   else:
    assert a['inverse_structurally_checked']==a['inverse_blocks']>0 and a['inverse_compared']==(a['inverse_blocks'] if arm=='audit' else 0)
    assert a['paired_experiment']==(arm=='experiment') and (a['oracle_ns']>0)==(arm=='audit')
    assert a['gpu_proofs']==4*a['inverse_batches'] and a['gpu_transfers']==2*a['inverse_batches']
   hashes=outputs(old,name)
   if block==0:
    for dec in ('libaom-av1','libdav1d'):
     out=r/(name+'-'+dec+'.yuv')
     run(name+'-'+dec,['ffmpeg','-nostdin','-hide_banner','-loglevel','error','-threads','1','-c:v',dec,'-i',r/(name+'.ivf'),'-map','0:v:0','-an','-pix_fmt','yuv420p','-f','rawvideo',out],False)
     assert out.read_bytes()==(r/(name+'.yuv')).read_bytes()
     out.unlink()
   rows.append(dict(tag=tag,block=block,arm=arm,external_ns=elapsed,rss_kib=rss,samples=samples,semantic=a,codec=x[1],exact=True,dual_decoder_replayed=block==0,hashes=hashes,source_sha256=sha(src)))
   (r/'paired.json').write_text(json.dumps(rows,indent=2)+'\n')
   print(name,round(elapsed/1e9,4),x[1]['wall_ns'],a.get('oracle_ns',0),flush=True)
   # All outputs verified against immutable baseline; retain hashes/raw counters.
   for ext in ['ivf','yuv','ledger','proposals','tile','key.ledger','key.proposals','key.tile']:
    (r/(name+('-' if ext.startswith('key.') else '.')+ext)).unlink()
decision=[]
for old in original:
 tag=old['tag'];ratios={};details={}
 for arm in ('audit','experiment'):
  pair=[]
  for b in range(3):
   base=next(v for v in rows if v['tag']==tag and v['block']==b and v['arm']=='cpu')
   cand=next(v for v in rows if v['tag']==tag and v['block']==b and v['arm']==arm)
   assert all(base['codec'][k]==cand['codec'][k] for k in ('sb','candidates','ac','prepared','conditional','reused'))
   assert base['hashes']==cand['hashes']
   pair.append(cand['external_ns']/base['external_ns'])
  ratios[arm]=pair
  details[arm]=dict(median=statistics.median(pair),minimum=min(pair),maximum=max(pair),passed=statistics.median(pair)<=.95 and max(pair)<=.98)
 decision.append(dict(tag=tag,ratios=ratios,details=details,seconds={a:statistics.median(v['external_ns']/1e9 for v in rows if v['tag']==tag and v['arm']==a) for a in arms},oracle_seconds=statistics.median(v['semantic']['oracle_ns']/1e9 for v in rows if v['tag']==tag and v['arm']=='audit')))
(r/'decision.json').write_text(json.dumps(decision,indent=2)+'\n')
print('DECISION',json.dumps(decision,separators=(',',':')),flush=True)
