"""Same-host, bounded native1080 GLOBALMV CPU/CUDA comparison.
Reuse explicitly SHA256-pinned build artifacts; verify exact archived CPU IVF,
recon and actual decision ledger parity before publishing independent decodes.
"""
import argparse,json,os,signal,sys
from pathlib import Path
from encode_cli import NativeCPU,execute,bounded_gpu,guard,sha,need
from video_qualification import evaluate,file_sha
from physical_hw_r2 import git_identity,decoder_identity

def compare(inp,reference,build_dir,pins,out,expected_head,decoders,qindex):
    need(qindex in (176,208,224),'native comparison QIndex')
    ident=git_identity(expected_head);i=json.loads((inp/'input.json').read_text());raw=(inp/'input.yuv').read_bytes()
    need(i['geometry']==[1920,1080] and i['frames']==2 and i['input_sha256']==sha(raw) and len(raw)==6220800,'exact native input')
    ref=json.loads((reference/'quality.json').read_text());need(ref['input']==i and ref['qindex']==qindex and ref['dual_decoder_exact'] and not ref['physical_cuda'] and file_sha(reference/'output.ivf')==ref['ivf_sha256'],'archived CPU reference')
    paths=[build_dir/x for x in ('native.so','motion.so','search.cubin')];need([file_sha(p) for p in paths]==pins,'build pins')
    need(os.sched_getaffinity(0)=={0},'CPU0 affinity')
    scope=bounded_gpu();before=guard.gpu_snapshot();opts=dict(visible_geometry=(1920,1080),adaptive=True,adaptive_inter=True,rd_zero=True)
    try:
        c=NativeCPU(paths[0],(1920,1088),max_frames=4,qindex=qindex);v,y,l,m=execute(raw,(0,),c,paths[1],**opts)
        need(v==(reference/'output.ivf').read_bytes() and sha(y)==ref['recon_sha256'],'CPU archived parity')
        guard.gpu_snapshot();g=NativeCPU(paths[0],(1920,1088),max_frames=4,qindex=qindex);a,b,k,n=execute(raw,(0,),g,paths[1],paths[2].read_bytes(),gpu_adaptive=True,**opts)
        d=n['device'];need((v,y,l)==(a,b,k),'actual CPU/CUDA ledger and stream parity');need(g.calls['native_ac']==0 and d['ac']>0 and d['ac']==d['compact_ac'] and all(d['by_size'].values()),'actual CUDA AC/no native AC fallback');need(d['hardware_profile']['physical'] and d['hardware_profile']['compute_capability']==[7,0] and d['context_destroyed'] and not d['cleanup_errors'] and d['device_plus_scratch']<=134217728 and d['frame_epoch']['published']==2 and d['frame_epoch']['active'] is None and d['buffer_transaction']['state']=='retired','physical resource retirement')
        after=guard.gpu_snapshot(require_idle=False);need(git_identity(expected_head)==ident and [file_sha(p) for p in paths]==pins,'source/build unchanged')
        out.mkdir(parents=True,exist_ok=False);(out/'output.ivf').write_bytes(a);(out/'recon.yuv').write_bytes(b)
        r=dict(schema='hw-r2.i02.native-adaptive-compare.v1',source=ident,build_sha256=dict(zip(('native','motion','cubin'),pins)),geometry=[1920,1080],frames=2,keys=[0],qindex=qindex,input_sha256=sha(raw),ivf_sha256=sha(a),recon_sha256=sha(b),bytes=len(a),adaptive_partition=True,adaptive_inter=True,gpu_adaptive=True,rd_zero=True,partition_motion=False,level=k['level'],metrics=n,before=before,after=after,scope=scope,cpu_metrics=m,cpu_native_calls=c.calls,gpu_native_calls=g.calls,ledger_sha256=sha(json.dumps(k,sort_keys=True,separators=(',',':')).encode()),ledger_exact=True,promotion=False)
        (out/'report.json').write_text(json.dumps(r,indent=2,sort_keys=True)+'\n');q=evaluate(inp,out,decoders,out/'quality');need(q['quality']==ref['quality'],'archived quality parity');print(json.dumps(r,sort_keys=True),flush=True)
    finally:signal.setitimer(signal.ITIMER_REAL,0)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--input-dir',type=Path,required=True);p.add_argument('--reference',type=Path,required=True);p.add_argument('--build-dir',type=Path,required=True);p.add_argument('--build-sha256',nargs=3,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--expected-head',required=True);p.add_argument('--bin-dir',type=Path,required=True);p.add_argument('--decoder-sha256',nargs=2,required=True);p.add_argument('--qindex',type=int,required=True);a=p.parse_args();compare(a.input_dir,a.reference,a.build_dir,a.build_sha256,a.out,a.expected_head,[(n,a.bin_dir/n,h) for n,h in zip(('aomdec','dav1d'),a.decoder_sha256)],a.qindex)
