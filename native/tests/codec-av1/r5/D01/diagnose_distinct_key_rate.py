"""Bounded key-only feasibility experiment following distinct360 cap failure.

Three fixed changed candidates on GOP2 key; no retry of rejected RD128,
no inter encoding, no packet cap changes and no formal authority.
"""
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

SCALES=(512,1024,2048)
def main():
    a=argparse.ArgumentParser()
    a.add_argument('--manifest',type=Path,required=True);a.add_argument('--out',type=Path,required=True)
    a=a.parse_args();before=cgroup();check_limits(before)
    c=config(a.manifest);inventory=verify_source();s=segment(2)
    with SOURCE.open('rb') as f:
        f.seek(s['first']*FRAME);raw=f.read(FRAME)
    need(len(raw)==FRAME,'distinct key extent')
    paths=pin_files(c['assets']);p={k:Path(v['path']) for k,v in c['expanded'].items()};spec=p['spec'].parent
    import encode_cli
    from encode_cli import NativeCPU
    from codec_aligned import edge_pad,visible_pixels,codec
    from rolling_refs import selected_header
    import os
    a.out.mkdir(mode=0o700);results=[]
    with exclusive():
        gpu_idle()
        for scale in SCALES:
            ap=private_module(SimpleNamespace(__file__=str(Path(__file__).parent/'research/g06f/f01/adaptive_partition.py')),f'distinct_key_{scale}')
            Native,prior,_,encoder=adapter(8,NativeCPU,codec.prior,selected_header,ap.encode_frame)
            with patch.dict(os.environ,{'GPU_AV1_CPU_PROJECTION':'avx2'}):native=Native(paths['native'],INTERNAL,max_frames=4,qindex=8,lane_cpu=0)
            native.rd_lambda*=scale
            root=a.out/f'rd{scale}';root.mkdir()
            with expanded_scope(native,encoder,spec,p['projection'],32,255,inter=True,anchor_lib=p['anchor'],validate_lib=p['validator']) as proj,entropy_scope(c['entropy_pin'],encoder) as entropy:
                with wave_scope(p['cubin'],spec,encoder.__globals__['ac'].validate_coeff) as wave,expanded_cost_scope(p['coeff'],encoder,spec,bridge=p['cost_bridge']) as cost:
                    with patch.multiple(native,create=True,frontier_enabled=True,motion_trials=True,submit_score_wave=wave.submit,consume_score_wave=wave.consume,d01_byte_pixels=True):
                        tile,recon,_=wave.encode(encoder,edge_pad(raw,VISIBLE),0,native,INTERNAL,visible_height=HEIGHT)
                    ce=cost.finish();stats=wave.finish(1)
                en=entropy.finish(1)
            gpu_idle()
            seq,_=prior.seq(VISIBLE,False,False);header,_=prior.header(8,(0,0,0,0,0),None,None,False)
            packet=prior.obu(2,b'')+seq+header+tile;shown=visible_pixels(recon)
            need(len(shown)==FRAME,'distinct key reconstruction extent')
            mse=sum((x-y)**2 for x,y in zip(raw[:WIDTH*HEIGHT],shown[:WIDTH*HEIGHT]))/(WIDTH*HEIGHT)
            result=dict(gop=2,frame=240,qindex=8,rd_scale=scale,packet_bytes=len(packet),packet_sha256=sha256(packet).hexdigest(),recon_sha256=sha256(shown).hexdigest(),y_psnr=10*math.log10(255**2/mse),source_frame_sha256=sha256(raw).hexdigest(),source_segment_sha256=s['segment_sha256'],projection=proj,gpu=stats,cost=ce,entropy=en,formal_authority=False,status='HOLD_PACKET_CAP',dual_decoder_exact=False)
            if len(packet)<=PACKET_CAP:
                proof=Timing().admit(0,packet,len(header)+len(tile))
                sink=StreamOutput(root/'encoded',width=WIDTH,height=HEIGHT,fps=FPS,frames=1,packet_cap=PACKET_CAP,context=dict(scope='distinct key rate feasibility',formal_authority=False,rd_scale=scale))
                sink.append_committed(0,packet,shown,True,evidence=dict(timing=proof))
                r=sink.seal(ffmpeg=str(paths['ffmpeg']),ffprobe=str(paths['ffprobe']),timeout=60)
                result.update(status='SCOPED_KEY_CAP_PASS',dual_decoder_exact=r['dual_decoder_exact'],ivf_sha256=r['ivf_sha256'])
            with (root/'result.json').open('x') as f:json.dump(result,f,sort_keys=True)
            results.append(result);print(json.dumps({k:result[k] for k in ('rd_scale','packet_bytes','y_psnr','status','dual_decoder_exact')},sort_keys=True),flush=True)
        gpu_idle()
    stable_limits(before,cgroup());need(verify_source()==inventory,'distinct key source drift')
    with (a.out/'report.json').open('x') as f:json.dump(dict(scope='fixed three changed key candidates',results=results,formal_authority=False),f,sort_keys=True)
if __name__=='__main__':main()
