"""Native real 4-frame combined half-pel/TX16 exact comparison producer.
CPU and CUDA execute independently, with atomic publication after dual decode.
Compare full ledger digest and output/reconstruction, not cross-host timing.
"""
import argparse,json,os,signal,tempfile
from pathlib import Path
from unittest.mock import patch
from encode_cli import NativeCPU,execute,bounded_gpu,guard
from physical_hw_r2 import FLAGS,CHILD,need,sha,git_identity,decoder_identity,isolated_environment
from video_qualification import evaluate,file_sha
from physical_frontier_check import idle

def profile(gpu,tx_search="full",motion_search="full",gpu_motion=False,gpu_fractional=False):
    return dict(CHILD if gpu else FLAGS,GPU_AV1_TX_NUMERIC_REUSE='1',GPU_AV1_TX_SEARCH=tx_search,GPU_AV1_MOTION_SEARCH=motion_search,GPU_AV1_EXPERIMENTAL_PARTITION_MOTION=str(int(gpu_motion)),GPU_AV1_EXPERIMENTAL_PARTITION_FRACTIONAL=str(int(gpu_fractional)))

def produce(a):
    from host_stage_profile import profile_host
    from native_coeff_plan import coefficient_plan
    from wide_mode import wide_mode
    ident=git_identity(a.expected_head);decoders=decoder_identity(a.bin_dir,a.decoder_sha256)
    i=json.loads((a.input_dir/'input.json').read_text());raw=(a.input_dir/'input.yuv').read_bytes()
    need(i['geometry']==[1920,1080] and i['frames']==4 and i['provenance']=='real_video' and not i['resize'] and len(raw)==12441600 and sha(raw)==i['input_sha256'],'exact native four-frame input')
    paths=[a.build_dir/x for x in ('native.so','motion.so')+ (('search.cubin',) if a.gpu else ())];need([file_sha(p) for p in paths]==a.build_sha256,'build pins')
    need(os.sched_getaffinity(0)=={0},'CPU0 affinity');out=a.out.resolve();need(not out.exists(),'fresh destination');out.parent.mkdir(parents=True,exist_ok=True)
    scope=bounded_gpu() if a.gpu else None
    try:
        before=idle() if a.gpu else None
        with patch.dict(os.environ,isolated_environment(os.environ,profile(a.gpu,a.tx_search,a.motion_search,a.gpu_motion,a.gpu_fractional)),clear=True):
            n=NativeCPU(paths[0],(1920,1088),max_frames=4,qindex=208,hardware_mode='reference')
            with coefficient_plan(a.coeff_plan,a.coeff_plan_sha256) as coeff_stats,profile_host(a.profile_host) as host_profile,wide_mode(getattr(a,"wide_fixed",False),a):
                v,y,l,m=execute(raw,(0,),n,paths[1],paths[2].read_bytes() if a.gpu else None,visible_geometry=(1920,1080),adaptive=True,adaptive_inter=True,rd_zero=True,intra_tx=True,tx_select=2,partition_motion=True,half=True,gpu_adaptive=a.gpu)
        if host_profile is not None:m["host_stage_profile"]=host_profile
        if coeff_stats is not None:
            need(coeff_stats["calls"]>0 and file_sha(a.coeff_plan)==a.coeff_plan_sha256,"native syntax consumption and binary pin")
            m["native_coeff_plan"]=dict(**coeff_stats,binary_sha256=a.coeff_plan_sha256)
        print('ENCODE_COMPLETE',a.gpu,m['wall_ms'],n.calls,m['tx_numeric_reuse'],flush=True)
        s=m['tx_numeric_reuse'];need(s['requests']==s['hits']+s['misses'] and s['hits']>0 and s['ac_avoided']>0 and s['peak_entries']<=20,'numeric reuse coverage')
        if a.tx_search=="coarse-error":
            z=m["tx_search"];need(z["portfolios"]==s["portfolios"] and z["evaluated_shapes"]<z["full_shapes"],"pruning consumed")
        if a.motion_search=="sse-best":
            z=m["motion_search"];need(z["evaluated_vectors"]==z["leaves"]+z["nonzero_evaluated"] and z["evaluated_vectors"]<z["full_vectors"],"motion pruning consumed")
        d=m['device'];after=guard.gpu_snapshot(require_idle=False) if a.gpu else None
        if a.gpu:need(n.calls['native_ac']==0 and d['ac']>0 and d['hardware_profile']['physical'] and d['hardware_profile']['compute_capability']==[7,0] and d['context_destroyed'] and not d['cleanup_errors'] and d['device_plus_scratch']<=134217728 and d['frame_epoch']['published']==4 and d['frame_epoch']['active'] is None and d['buffer_transaction']['state']=='retired','physical resources/no AC fallback')
        else:need(d is None and n.calls['native_ac']>0,'CPU reference')
        need(git_identity(a.expected_head)==ident and [file_sha(p) for p in paths]==a.build_sha256,'source/build unchanged')
        with tempfile.TemporaryDirectory(prefix='.native-chain-',dir=out.parent) as t:
            p=Path(t)/'publish';p.mkdir();(p/'output.ivf').write_bytes(v);(p/'recon.yuv').write_bytes(y)
            r=dict(schema='hw-r2.native-combined-chain.v1',source=ident,build_sha256=dict(zip(('native','motion','cubin'),a.build_sha256)),geometry=[1920,1080],frames=4,keys=[0],qindex=208,input_sha256=sha(raw),ivf_sha256=sha(v),recon_sha256=sha(y),bytes=len(v),level=l['level'],adaptive_partition=True,adaptive_inter=True,rd_zero=True,intra_tx=True,tx_select=True,tx16=True,partition_motion=True,half_pel=True,gpu_adaptive=a.gpu,flags=profile(a.gpu,a.tx_search,a.motion_search,a.gpu_motion,a.gpu_fractional),metrics=m,wide_fixed=getattr(a,'wide_fixed',False),async_wide=getattr(a,'async_wide',False),native_calls=n.calls,ledger_sha256=sha(json.dumps(l,sort_keys=True,separators=(',',':')).encode()),before=before,after=after,scope=scope,promotion=False)
            (p/'report.json').write_text(json.dumps(r,indent=2,sort_keys=True)+'\n');q=evaluate(a.input_dir,p,[(name,a.bin_dir/name,h) for name,h in zip(('aomdec','dav1d'),a.decoder_sha256)],p/'quality');need(q['dual_decoder_exact'],'dual decode')
            need(not out.exists(),'destination appeared');p.rename(out);print('PUBLISHED',r['ivf_sha256'],r['ledger_sha256'],q['quality']['all_samples']['psnr_db'],flush=True)
    finally:signal.setitimer(signal.ITIMER_REAL,0)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--gpu',action='store_true');p.add_argument('--wide-fixed',action='store_true');p.add_argument('--async-wide',action='store_true');p.add_argument('--profile-host',action='store_true');p.add_argument('--coeff-plan',type=Path);p.add_argument('--coeff-plan-sha256');p.add_argument('--gpu-motion',action='store_true');p.add_argument('--gpu-fractional',action='store_true');p.add_argument('--motion-search',choices=('full','sse-best'),default='full');p.add_argument('--tx-search',choices=('full','coarse-error'),default='full');p.add_argument('--input-dir',type=Path,required=True);p.add_argument('--build-dir',type=Path,required=True);p.add_argument('--build-sha256',nargs='+',required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--expected-head',required=True);p.add_argument('--bin-dir',type=Path,required=True);p.add_argument('--decoder-sha256',nargs=2,required=True);produce(p.parse_args())
