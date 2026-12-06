"""Bounded real native TX16 same-host ABBA root+child wave experiment."""
import argparse,json,os,signal,tempfile
from pathlib import Path
from unittest.mock import patch
from encode_cli import NativeCPU,execute,bounded_gpu,guard
from physical_hw_r2 import FLAGS,CHILD,need,sha,git_identity,decoder_identity,isolated_environment,summary,check_metrics,decode
from video_qualification import file_sha
from physical_frontier_check import idle

def plan():
    return dict(case='native-tx16-child',phase='abba',geometry=[1920,1080],frames=2,keys=[0],qindex=208,runs=[dict(arm=a,flags=f.copy()) for a,f in [('reference',FLAGS),('candidate',CHILD),('candidate',CHILD),('reference',FLAGS)]],promotion=False)

def compare(args):
    p=plan();identity=git_identity(args.expected_head);decoders=decoder_identity(args.bin_dir,args.decoder_sha256)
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
                    n=NativeCPU(paths[0],(1920,1088),max_frames=4,qindex=208,hardware_mode='reference')
                    v,y,l,m=execute(raw,(0,),n,paths[1],paths[2].read_bytes(),visible_geometry=(1920,1080),adaptive=True,adaptive_inter=True,rd_zero=True,intra_tx=True,tx_select=2,gpu_adaptive=True)
                need(v==expected and sha(y)==ref['recon_sha256'] and n.calls['native_ac']==0,'exact CPU parity/no AC fallback')
                check_metrics(p,run,m,66530);d=m['device'];need(d['buffer_transaction']['state']=='retired','transaction retired')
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
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--input-dir',type=Path,required=True);p.add_argument('--reference',type=Path,required=True);p.add_argument('--build-dir',type=Path,required=True);p.add_argument('--build-sha256',nargs=3,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--expected-head',required=True);p.add_argument('--bin-dir',type=Path,required=True);p.add_argument('--decoder-sha256',nargs=2,required=True);compare(p.parse_args())
