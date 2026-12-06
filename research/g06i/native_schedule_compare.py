"""Bounded real native TX16 same-host ABBA root+child wave experiment."""
import argparse,json,os,signal,tempfile,time
from pathlib import Path
from unittest.mock import patch
from encode_cli import NativeCPU,execute,bounded_gpu,guard
from physical_hw_r2 import FLAGS,CHILD,need,sha,git_identity,decoder_identity,isolated_environment,summary,check_metrics,decode
from video_qualification import file_sha
from physical_frontier_check import idle

def plan(case='child',phase='abba'):
    need(case in ('child','projection','reuse','small') and phase in ('abba','stages'),'comparison profile')
    a,b=(FLAGS,CHILD) if case=='child' else (CHILD,dict(CHILD,GPU_AV1_CPU_PROJECTION='avx2')) if case=='projection' else (CHILD,dict(CHILD,GPU_AV1_TX_NUMERIC_REUSE='1'))
    if case=='reuse':a=dict(a,GPU_AV1_TX_NUMERIC_REUSE='0')
    if case=='small':
        a=dict(CHILD,GPU_AV1_TX_NUMERIC_REUSE='1')
        b=dict(a,GPU_AV1_EXPERIMENTAL_SMALL_SCORE='1')
    order=[('reference',a),('candidate',b)]
    if phase=='abba':order += [('candidate',b),('reference',a)]
    return dict(case='native-tx16-'+case,phase=phase,geometry=[1920,1080],frames=2,keys=[0],qindex=208,runs=[dict(arm=name,flags=dict(f,GPU_AV1_PROFILE_STAGES=str(int(phase=='stages')))) for name,f in order],promotion=False)

class ProfiledNative(NativeCPU):
    """Inclusive Python/native anchor duration; no timers in ABBA."""
    def __init__(self,*a,**kw):
        super().__init__(*a,**kw)
        self.anchor_stats={n:dict(count=0,ns=0) for n in (16,32,64)}
    def adaptive_anchor(self,n,*a,**kw):
        t=time.perf_counter_ns();r=super().adaptive_anchor(n,*a,**kw)
        self.anchor_stats[n]['ns']+=time.perf_counter_ns()-t
        self.anchor_stats[n]['count']+=1
        return r

def compare(args):
    p=plan(args.case,args.phase);identity=git_identity(args.expected_head);decoders=decoder_identity(args.bin_dir,args.decoder_sha256)
    inp=json.loads((args.input_dir/'input.json').read_text());raw=(args.input_dir/'input.yuv').read_bytes();ref=json.loads((args.reference/'quality.json').read_text());expected=(args.reference/'output.ivf').read_bytes()
    need(inp==ref['input'] and inp['geometry']==p['geometry'] and inp['frames']==2 and len(raw)==6220800 and sha(raw)==inp['input_sha256'] and ref['qindex']==208 and ref['dual_decoder_exact'] and not ref['physical_cuda'] and sha(expected)==ref['ivf_sha256'],'archived input/reference')
    paths=[args.build_dir/x for x in ('native.so','motion.so','search.cubin')];need([file_sha(x) for x in paths]==args.build_sha256,'build pins');need(os.sched_getaffinity(0)=={0},'CPU0 affinity')
    out=args.out.resolve();need(not out.exists(),'fresh destination');out.parent.mkdir(parents=True,exist_ok=True)
    scope=bounded_gpu();runs=[];exact=None
    try:
        before=idle()
        with tempfile.TemporaryDirectory(prefix='.native-wave-',dir=out.parent) as t:
            dst=Path(t)/'publish';dst.mkdir()
            for i,run in enumerate(p['runs']):
                start=idle()
                with patch.dict(os.environ,isolated_environment(os.environ,run['flags']),clear=True):
                    n=(ProfiledNative if args.phase=="stages" else NativeCPU)(paths[0],(1920,1088),max_frames=4,qindex=208,hardware_mode='reference')
                    v,y,l,m=execute(raw,(0,),n,paths[1],paths[2].read_bytes(),visible_geometry=(1920,1080),adaptive=True,adaptive_inter=True,rd_zero=True,intra_tx=True,tx_select=2,gpu_adaptive=True)
                need(v==expected and sha(y)==ref['recon_sha256'] and n.calls['native_ac']==0,'exact CPU parity/no AC fallback')
                # Native experiment uses the direct fused anchor, not codec dispatch.
                # Check all device metrics; verify actual chosen anchor separately.
                stats=m.get('tx_numeric_reuse')
                enabled=run['flags'].get('GPU_AV1_TX_NUMERIC_REUSE','0')=='1'
                need((stats is not None)==enabled,'reuse admission')
                if enabled:
                    need(stats['requests']==stats['hits']+stats['misses'] and stats['hits']>0 and stats['ac_avoided']>0 and stats['peak_entries']<=20,'reuse coverage')
                avoided=stats['ac_avoided'] if enabled else 0;hits=stats['hits'] if enabled else 0
                check_metrics(p,dict(run,flags=dict(run['flags'],GPU_AV1_CPU_PROJECTION='reference')),m,66530-avoided)
                expected_projection=run['flags']['GPU_AV1_CPU_PROJECTION']
                need(n.projection_suffix==('_avx2' if expected_projection=='avx2' else '') and n.calls['projections']==48780-hits and n.calls['dc']==48780-hits,'actual anchor variant/count')
                if expected_projection=='avx2':need(m['hardware']['projection_variant']=='cpu.avx2.project_ac','AVX2 ISA variant')
                if args.phase=='stages':
                    need(sum(z['count'] for z in n.anchor_stats.values())==48780-hits,'profiled anchor coverage');m['anchor_profile']=dict(by_size=n.anchor_stats,scope='inclusive host anchor call; not exclusive kernel time')
                d=m['device'];need(d['buffer_transaction']['state']=='retired','transaction retired')
                if exact is None:exact=(v,y,l)
                need(exact==(v,y,l),'ABBA exact ledger/reconstruction');after=guard.gpu_snapshot(require_idle=False)
                runs.append(dict(arm=run['arm'],flags=run['flags'],metrics=m,native_calls=n.calls,before=start,after=after))
                print('ARM',i,run['arm'],m['wall_ms'],d['launches'],flush=True)
            decode(guard,decoders,dst,v,y)
            need(git_identity(args.expected_head)==identity and [file_sha(x) for x in paths]==args.build_sha256,'source/build unchanged')
            r=dict(schema='hw-r2.native-schedule-abba.v1',source=identity,build_sha256=dict(zip(('native','motion','cubin'),args.build_sha256)),plan=p,scope=scope,before=before,after=guard.gpu_snapshot(require_idle=False),input=inp,input_sha256=sha(raw),ivf_sha256=sha(v),recon_sha256=sha(y),ledger_sha256=sha(json.dumps(l,sort_keys=True,separators=(',',':')).encode()),ledger_exact=True,dual_decoder_exact=True,decoders=decoders,physical_cuda=True,runs=runs,summary=summary(p,runs),promotion=False)
            (dst/'report.json').write_text(json.dumps(r,indent=2,sort_keys=True)+'\n');(dst/'aom.yuv').unlink();(dst/'dav.yuv').unlink();need(not out.exists(),'destination appeared');dst.rename(out);print('COMPARISON_PASS',r['summary'],flush=True)
    finally:signal.setitimer(signal.ITIMER_REAL,0)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--case',choices=('child','projection','reuse','small'),default='child');p.add_argument('--phase',choices=('abba','stages'),default='abba');p.add_argument('--input-dir',type=Path,required=True);p.add_argument('--reference',type=Path,required=True);p.add_argument('--build-dir',type=Path,required=True);p.add_argument('--build-sha256',nargs=3,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--expected-head',required=True);p.add_argument('--bin-dir',type=Path,required=True);p.add_argument('--decoder-sha256',nargs=2,required=True);compare(p.parse_args())
