import pathlib,sys,subprocess as s,json,hashlib
r,p,o,alg=map(pathlib.Path,sys.argv[1:]); original=json.loads((p/'observations.json').read_text()); rows=[]
def sha(f):
 with f.open('rb') as x:return hashlib.file_digest(x,'sha256').hexdigest()
def run(name,args):
 with (r/(name+'.log')).open('w') as out,(r/(name+'.err')).open('w') as err:
  z=s.run(['/usr/bin/time','-v']+list(map(str,args)),stdout=out,stderr=err,timeout=90)
 assert z.returncode==0,(name,(r/(name+'.err')).read_text()[-2000:])
 rss=int(next(a for a in (r/(name+'.err')).read_text().splitlines() if 'Maximum resident set size' in a).rsplit(':',1)[1]);assert rss<=256*1024
 return rss
for old in original:
 tag=old['tag'];w,h=old['geometry'];src=pathlib.Path('/home/cc/build/hw-r5-h2-positive.hprlOl/small.yuv') if tag=='small' else p/(tag+'-source.yuv')
 assert sha(src)==old['source_sha256']
 rss=run(tag,[o/'ip_cpu_physical_real',alg,src,w,h,r/tag])
 x=[json.loads(a) for a in (r/(tag+'.log')).read_text().splitlines()]
 sb=old['frames'][1]['sb'];a=x[0]
 assert a['physical_windows']==((sb+3)//4)+((sb+1)//2) and a['host_windows']==6 and a['physical_tasks']==3*sb and a['ordered_receipts']==2*sb and a['physical_proofs']==5*sb and a['retired_leases']==3*((sb+3)//4)+6*((sb+1)//2) and a['certificates']==0 and a['normative_rd_commits']==sb and a['split_rd'] and 1<=a['payload_peak_live']<=2
 for ext in ('ivf','yuv','ledger','proposals','tile'):
  expected=p/(tag+'-session'+('-f1' if ext in ('ledger','proposals','tile') else '')+'.'+ext)
  assert (r/(tag+'.'+ext)).read_bytes()==expected.read_bytes(),(tag,ext)
 for ext in ('ledger','proposals','tile'):assert (r/(tag+'-key.'+ext)).read_bytes()==(p/(tag+'-session-f0.'+ext)).read_bytes(),(tag,ext)
 for dec in ('libaom-av1','libdav1d'):
  out=r/(tag+'-'+dec+'.yuv')
  run(tag+'-'+dec,['ffmpeg','-nostdin','-hide_banner','-loglevel','error','-threads','1','-c:v',dec,'-i',r/(tag+'.ivf'),'-map','0:v:0','-an','-pix_fmt','yuv420p','-f','rawvideo',out])
  assert out.read_bytes()==(r/(tag+'.yuv')).read_bytes()
 for mode,binary in [('combined','ip_cpu_physical_real'),('semantic','ip_semantic_real'),('abi','ip_session_real')]:
  prefix=tag+'-'+mode
  args=[o/binary,alg,src,w,h,r/prefix]
  if mode=='combined':args.append('combined')
  run(prefix,args)
  for ext in ('ivf','yuv'):assert (r/(prefix+'.'+ext)).read_bytes()==(r/(tag+'.'+ext)).read_bytes()
  for i in (0,1):
   for ext in ('ledger','proposals','tile'):
    suffix=('-f'+str(i)) if mode=='abi' else ('-key' if i==0 else '')
    assert (r/(prefix+suffix+'.'+ext)).read_bytes()==(r/(tag+('-key' if i==0 else '')+'.'+ext)).read_bytes(),(mode,tag,ext)
  if mode=='combined':
   comb=json.loads((r/(prefix+'.log')).read_text().splitlines()[0]);assert not comb['split_rd'] and comb['normative_rd_commits']==0
 rows.append(dict(tag=tag,legacy_paths_exact=True,source_sha256=sha(src),semantic=a,codec=x[1],exact=True,dual_decoder_exact=True,rss_kib=rss,hashes={q.name:sha(q) for q in r.glob(tag+'*') if q.is_file()}))
 print(tag,a,flush=True);(r/'observations.json').write_text(json.dumps(rows,indent=2)+'\n')
for mode in ('fault','fault-rd'):
 run(mode,[o/'ip_cpu_physical_real',alg,'/home/cc/build/hw-r5-h2-positive.hprlOl/small.yuv',640,384,r/mode,mode])
 assert json.loads((r/(mode+'.log')).read_text())=={'post_compute_fault':True,'rd_precommit':mode=='fault-rd','no_partial_gop':True,'quiescent':True}
 print(mode,(r/(mode+'.log')).read_text(),flush=True)
