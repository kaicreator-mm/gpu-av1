"""Two fixed 64-slot key feasibility arms; isolated ABI and no formal admission."""
import argparse,json,math
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from hashlib import sha256
from schedule_portfolio import need
from stream_output import StreamOutput,digest_file
from expanded_dual import config
from expanded_source import SOURCE,segment,verify_source
from expanded_residual import expanded_scope
from expanded_wave import wave_scope
from expanded_coeff import expanded_cost_scope
from persistent_entropy import entropy_scope
from wide_quantizer import adapter,private_module
from wide_pair import pin_files
from wide_reference import INTERNAL,VISIBLE
from wide_gop import FRAME,WIDTH,HEIGHT,FPS
from wide_persistent import Timing,PACKET_CAP
from panel_host import exclusive,gpu_idle,cgroup,check_limits,stable_limits

ARMS=((2,768,"strong20"),(2,1024,"strong20"))
from frequency64_portfolio import portfolio_scope
from expanded_key_rate import feedback_scope
from contextlib import nullcontext
def main():
    a=argparse.ArgumentParser()
    a.add_argument('--project64',type=Path,required=True);a.add_argument('--coeff64',type=Path,required=True);a.add_argument('--cubin64',type=Path,required=True);a.add_argument('--pins',type=Path,required=True);a.add_argument('--manifest',type=Path,required=True);a.add_argument('--out',type=Path,required=True)
    a=a.parse_args();before=cgroup();check_limits(before)
    c=config(a.manifest);inventory=verify_source();pins=json.loads(a.pins.read_text());need(pins=={k:digest_file(getattr(a,k)) for k in ('project64','coeff64','cubin64')},'frequency64 artifact pins')
    paths=pin_files(c['assets']);p={k:Path(v['path']) for k,v in c['expanded'].items()};spec=p['spec'].parent
    import encode_cli
    from encode_cli import NativeCPU
    from codec_aligned import edge_pad,visible_pixels,codec
    from rolling_refs import selected_header
    import os
    a.out.mkdir(mode=0o700);results=[]
    with exclusive():
        gpu_idle()
        for gop,scale,mode in ARMS:
            s=segment(gop)
            with SOURCE.open('rb') as f:
                f.seek(s['first']*FRAME);raw=f.read(FRAME)
            need(len(raw)==FRAME,'distinct key extent')
            padded=edge_pad(raw,VISIBLE)
            ap=private_module(SimpleNamespace(__file__=str(Path(__file__).parent/'research/g06f/f01/adaptive_partition.py')),f'distinct_key_{gop}_{scale}_{mode}')
            Native,prior,_,encoder=adapter(8,NativeCPU,codec.prior,selected_header,ap.encode_frame)
            with patch.dict(os.environ,{'GPU_AV1_CPU_PROJECTION':'avx2'}):native=Native(paths['native'],INTERNAL,max_frames=4,qindex=8,lane_cpu=0)
            native.rd_lambda*=scale or 1
            root=a.out/f'gop{gop}-rd{scale}-{mode}';root.mkdir()
            with expanded_scope(native,encoder,spec,a.project64,64,255) as proj,entropy_scope(c['entropy_pin'],encoder) as entropy:
                with wave_scope(a.cubin64,spec,encoder.__globals__['ac'].validate_coeff,prefix=64) as wave,expanded_cost_scope(a.coeff64,encoder,spec,prefix=64) as cost:
                    with patch.multiple(native,create=True,frontier_enabled=True,motion_trials=True,submit_score_wave=wave.submit,consume_score_wave=wave.consume,d01_byte_pixels=True),portfolio_scope(native,encoder,mode) as portfolio:
                        tile,recon,_=wave.encode(encoder,padded,0,native,INTERNAL,visible_height=HEIGHT)
                    rc=dict(portfolio)
                    ce=cost.finish();stats=wave.finish(1)
                en=entropy.finish(1)
            gpu_idle()
            seq,_=prior.seq(VISIBLE,False,False);header,_=prior.header(8,(0,0,0,0,0),None,None,False)
            packet=prior.obu(2,b'')+seq+header+tile;shown=visible_pixels(recon)
            need(len(shown)==FRAME,'distinct key reconstruction extent')
            mse=sum((x-y)**2 for x,y in zip(raw[:WIDTH*HEIGHT],shown[:WIDTH*HEIGHT]))/(WIDTH*HEIGHT)
            result=dict(gop=gop,frame=s['first'],qindex=8,rd_scale=scale,portfolio=rc,mode=mode,packet_bytes=len(packet),packet_sha256=sha256(packet).hexdigest(),recon_sha256=sha256(shown).hexdigest(),y_psnr=10*math.log10(255**2/mse),source_frame_sha256=sha256(raw).hexdigest(),source_segment_sha256=s['segment_sha256'],pins=pins,projection=proj,gpu=stats,cost=ce,entropy=en,formal_authority=False,status='HOLD_PACKET_CAP',dual_decoder_exact=False)
            if len(packet)<=PACKET_CAP:
                proof=Timing().admit(0,packet,len(header)+len(tile))
                sink=StreamOutput(root/'encoded',width=WIDTH,height=HEIGHT,fps=FPS,frames=1,packet_cap=PACKET_CAP,context=dict(scope='distinct key rate feasibility',formal_authority=False,rd_scale=scale))
                sink.append_committed(0,packet,shown,True,evidence=dict(timing=proof))
                r=sink.seal(ffmpeg=str(paths['ffmpeg']),ffprobe=str(paths['ffprobe']),timeout=60)
                result.update(status='SCOPED_KEY_CAP_PASS',dual_decoder_exact=r['dual_decoder_exact'],ivf_sha256=r['ivf_sha256'])
            with (root/'result.json').open('x') as f:json.dump(result,f,sort_keys=True)
            results.append(result);print(json.dumps({k:result[k] for k in ('gop','rd_scale','mode','packet_bytes','y_psnr','status','dual_decoder_exact')},sort_keys=True),flush=True)
        gpu_idle()
    stable_limits(before,cgroup());need(verify_source()==inventory,'distinct key source drift')
    with (a.out/'report.json').open('x') as f:json.dump(dict(scope='frequency64 key feasibility',results=results,formal_authority=False),f,sort_keys=True)
if __name__=='__main__':main()
