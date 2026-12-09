import pathlib,sys,subprocess as s,json,hashlib,time
r,p,o,alg,cubin=map(pathlib.Path,sys.argv[1:]); original=json.loads((p/'observations.json').read_text()); rows=[]
def sha(f):
 with f.open('rb') as x:return hashlib.file_digest(x,'sha256').hexdigest()
def run(name,args,gpu=False):
 samples=[];start=time.monotonic_ns()
 with (r/(name+'.log')).open('w') as out,(r/(name+'.err')).open('w') as err:
  z=s.Popen(['/usr/bin/time','-v']+list(map(str,args)),stdout=out,stderr=err)
  try:
   while z.poll() is None:
    if gpu:
     v=s.check_output(['nvidia-smi','--query-gpu=memory.used,utilization.gpu','--format=csv,noheader,nounits'],text=True,timeout=5)
     m,u=map(int,v.strip().split(','));samples.append([time.monotonic_ns()-start,m,u]);assert m<=1056,(name,m)
    if time.monotonic_ns()-start>120000000000:raise RuntimeError('process timeout')
    time.sleep(.08)
  finally:
   if z.poll() is None:z.kill();z.wait()
 if gpu:(r/(name+'.gpu.json')).write_text(json.dumps(samples)+'\n')
 assert z.returncode==0,(name,(r/(name+'.err')).read_text()[-2000:])
 rss=int(next(a for a in (r/(name+'.err')).read_text().splitlines() if 'Maximum resident set size' in a).rsplit(':',1)[1]);assert rss<=256*1024
 if gpu:
  assert not s.check_output(['nvidia-smi','--query-compute-apps=pid','--format=csv,noheader,nounits'],text=True).strip()
  assert int(s.check_output(['nvidia-smi','--query-gpu=memory.used','--format=csv,noheader,nounits'],text=True).strip())==0
 return rss,max((a[1] for a in samples),default=0)
for old in original:
 tag=old['tag'];w,h=old['geometry'];src=pathlib.Path('/home/cc/build/hw-r5-h2-positive.hprlOl/small.yuv') if tag=='small' else p/(tag+'-source.yuv')
 assert sha(src)==old['source_sha256']
 rss,gpu_peak=run(tag,[o/'ip_mixed_physical_real',alg,src,w,h,r/tag,cubin],True)
 x=[json.loads(a) for a in (r/(tag+'.log')).read_text().splitlines()];a=x[0];sb=old['frames'][1]['sb']
 assert a['actual_mixed'] and a['numeric_bodies']==a['normative_rd_commits']==sb and a['physical_tasks']==2*sb and a['physical_proofs']==4*sb and a['payload_peak_live']==2
 assert a['gpu_launches']==a['inverse_batches'] and a['gpu_proofs']==4*a['inverse_batches'] and a['gpu_transfers']==2*a['inverse_batches'] and a['inverse_compared']==a['inverse_blocks']>0
 assert a['h2d']==a['inverse_blocks']*5123*4 and a['d2h']==a['inverse_blocks']*9218*4
 for ext in ('ivf','yuv','ledger','proposals','tile'):
  expected=p/(tag+'-session'+('-f1' if ext in ('ledger','proposals','tile') else '')+'.'+ext)
  assert (r/(tag+'.'+ext)).read_bytes()==expected.read_bytes(),(tag,ext)
 for ext in ('ledger','proposals','tile'):assert (r/(tag+'-key.'+ext)).read_bytes()==(p/(tag+'-session-f0.'+ext)).read_bytes(),(tag,ext)
 for dec in ('libaom-av1','libdav1d'):
  out=r/(tag+'-'+dec+'.yuv')
  run(tag+'-'+dec,['ffmpeg','-nostdin','-hide_banner','-loglevel','error','-threads','1','-c:v',dec,'-i',r/(tag+'.ivf'),'-map','0:v:0','-an','-pix_fmt','yuv420p','-f','rawvideo',out])
  assert out.read_bytes()==(r/(tag+'.yuv')).read_bytes()
 for mode,binary in [('cpu','ip_cpu_physical_real'),('semantic','ip_semantic_real'),('abi','ip_session_real')]:
  prefix=tag+'-'+mode
  run(prefix,[o/binary,alg,src,w,h,r/prefix])
  for ext in ('ivf','yuv'):assert (r/(prefix+'.'+ext)).read_bytes()==(r/(tag+'.'+ext)).read_bytes()
  for j in (0,1):
   for ext in ('ledger','proposals','tile'):
    suffix=('-f'+str(j)) if mode=='abi' else ('-key' if j==0 else '')
    assert (r/(prefix+suffix+'.'+ext)).read_bytes()==(r/(tag+('-key' if j==0 else '')+'.'+ext)).read_bytes(),(mode,tag,ext)
 rows.append(dict(tag=tag,source_sha256=sha(src),semantic=a,codec=x[1],exact=True,dual_decoder_exact=True,cpu_semantic_abi_exact=True,rss_kib=rss,gpu_sample_peak_mib=gpu_peak,hashes={q.name:sha(q) for q in r.glob(tag+'*') if q.is_file()}))
 print(tag,a,'gpu_sample_peak',gpu_peak,flush=True);(r/'observations.json').write_text(json.dumps(rows,indent=2)+'\n')
run('gpu-fault',[o/'ip_mixed_physical_real',alg,'/home/cc/build/hw-r5-h2-positive.hprlOl/small.yuv',640,384,r/'gpu-fault',cubin,'fault'],True)
assert json.loads((r/'gpu-fault.log').read_text())=={'actual_gpu_fault':True,'no_partial_gop':True,'quiescent':True,'committed_inverse_batches':0}
assert not (r/'gpu-fault.ivf').exists()
print('FAULT', (r/'gpu-fault.log').read_text(),flush=True)
