"""Pinned six-frame native closed-GOP producer; one independently decodable stream."""
import argparse,json,os,signal,tempfile
from pathlib import Path
from unittest.mock import patch
from encode_cli import NativeCPU,bounded_gpu,guard
from stream_cli import stream
from stream_quality import evaluate_stream
from physical_hw_r2 import need,git_identity,decoder_identity,isolated_environment
from physical_frontier_check import idle
from native_chain_compare import profile
from video_qualification import file_sha

def produce(a):
    need(not a.gpu_motion or a.gpu,'GPU motion requires CUDA');need(not a.gpu_fractional or a.gpu_motion,'fractional requires integer GPU motion')
    identity=git_identity(a.expected_head);decoder_identity(a.bin_dir,a.decoder_sha256)
    i=json.loads((a.input_dir/'input.json').read_text());raw=a.input_dir/'input.yuv'
    need(i['geometry']==[1920,1080] and i['frames']==6 and i['provenance']=='real_video' and not i['resize'] and raw.stat().st_size==18662400 and file_sha(raw)==i['input_sha256'],'native six-frame input')
    paths=[a.build_dir/x for x in ('native.so','motion.so')+(('search.cubin',) if a.gpu else ())];need([file_sha(x) for x in paths]==a.build_sha256,'build pins');need(os.sched_getaffinity(0)=={0},'CPU0')
    out=a.out.resolve();need(not out.exists(),'fresh destination');out.parent.mkdir(parents=True,exist_ok=True)
    scope=bounded_gpu() if a.gpu else None
    try:
        before=idle() if a.gpu else None
        with tempfile.TemporaryDirectory(prefix='.native-stream-',dir=out.parent) as t:
            p=Path(t)/'publish';flags=profile(a.gpu,'coarse-error','sse-best',a.gpu_motion,a.gpu_fractional)
            with patch.dict(os.environ,isolated_environment(os.environ,flags),clear=True):
                n=NativeCPU(paths[0],(1920,1088),max_frames=4,qindex=208,hardware_mode='reference')
                r=stream(raw,p,(1920,1080),3,n,paths[1],paths[2].read_bytes() if a.gpu else None,rd_zero=True,half=True,adaptive=True,adaptive_inter=True,partition_motion=True,tx_select=2,intra_tx=True,gpu_adaptive=a.gpu)
            rows=[json.loads(l) for l in (p/'groups.jsonl').read_text().splitlines()];need(r['frames']==6 and r['groups']==2 and [x['frames'] for x in rows]==[3,3] and [x['first'] for x in rows]==[0,3] and r['input_sha256']==i['input_sha256'],'group schedule')
            for row in rows:
                m=row['metrics'];d=m['device'];c=row['native_calls'];need(m['tx_search']['evaluated_shapes']<m['tx_search']['full_shapes'] and m['motion_search']['evaluated_vectors']<m['motion_search']['full_vectors'],'actual pruning')
                if a.gpu:need(c['native_ac']==0 and d['ac']>0 and d['hardware_profile']['physical'] and d['context_destroyed'] and not d['cleanup_errors'] and d['frame_epoch']['published']==3 and d['frame_epoch']['active'] is None and d['buffer_transaction']['state']=='retired' and d['device_plus_scratch']<=134217728,'physical GOP transaction')
                else:need(d is None and c['native_ac']>0,'CPU reference')
                if a.gpu_motion:
                    motion=d['partition_motion_gpu'];need(motion['frames']==2 and motion['computed_blocks']==5100 and motion['searches']==4800 and motion['launches']==20 and not motion['active'],'physical integer GOP coverage')
                    if a.gpu_fractional:
                        f=motion['fractional'];need(f['frames']==2 and f['computed_blocks']==f['searches']==4800 and f['launches']==10 and m['motion_prediction_reuse']['plane_misses']==0,'physical fractional GOP coverage')
            need(git_identity(a.expected_head)==identity and [file_sha(x) for x in paths]==a.build_sha256,'source/build unchanged')
            r.update(source=identity,build_sha256=dict(zip(('native','motion','cubin'),a.build_sha256)),flags=flags,native_calls=n.calls,scope_gpu=scope,before=before,after=guard.gpu_snapshot(require_idle=False) if a.gpu else None,promotion=False)
            (p/'report.json').write_text(json.dumps(r,indent=2,sort_keys=True)+'\n');q=evaluate_stream(a.input_dir,p,[(name,a.bin_dir/name,h) for name,h in zip(('aomdec','dav1d'),a.decoder_sha256)],p/'quality');need(q['dual_decoder_exact'],'dual decode');need(not out.exists(),'destination appeared');p.rename(out);print('PUBLISHED',r['ivf_sha256'],r['recon_sha256'],q['quality']['all_samples']['psnr_db'],r['wall_ms'],flush=True)
    finally:signal.setitimer(signal.ITIMER_REAL,0)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--gpu',action='store_true');p.add_argument('--gpu-motion',action='store_true');p.add_argument('--gpu-fractional',action='store_true');p.add_argument('--input-dir',type=Path,required=True);p.add_argument('--build-dir',type=Path,required=True);p.add_argument('--build-sha256',nargs='+',required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--expected-head',required=True);p.add_argument('--bin-dir',type=Path,required=True);p.add_argument('--decoder-sha256',nargs=2,required=True);produce(p.parse_args())
