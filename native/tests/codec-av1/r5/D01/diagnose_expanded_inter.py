"""Bounded physical rolling Q8/32/255 diagnostic; no formal admission."""
import argparse,json,os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from schedule_portfolio import need
from stream_output import StreamOutput,digest_file
from wide_pair import pin_files
from wide_reference import INTERNAL,VISIBLE,wide_owner
from wide_gop import FRAME,WIDTH,HEIGHT,FPS
from wide_persistent import encode_stream,PACKET_CAP
from wide_quantizer import adapter,private_module
from expanded_residual import expanded_scope
from expanded_score import score_scope
from persistent_entropy import entropy_scope
from panel_host import exclusive,gpu_idle,cgroup,check_limits,stable_limits

def main():
    p=argparse.ArgumentParser()
    for k in ('manifest','spec','lib','cubin','out'):p.add_argument('--'+k,type=Path,required=True)
    p.add_argument('--coeff',type=Path)
    a=p.parse_args();before=cgroup();check_limits(before,cpus=(0,))
    c=json.loads(a.manifest.read_text());paths=pin_files(c['assets']);src=Path(c['source'])
    need(c['frames']==8 and c['provenance']=='owner_supplied_nonholdout' and src.stat().st_size==8*FRAME and digest_file(src)==c['normalized_sha256'],'expanded inter source scope')
    need(digest_file(a.cubin)=='5e1d2ecf27fefd9e619527025ce3ea7bf14a1429281c80988874b908d9996cfb' and digest_file(a.lib)=='104891ebc87131838f603bcc8f4f217284f212f157e48a3d90c59af3194725bd','expanded provider pin')
    import encode_cli
    from contextlib import nullcontext
    from expanded_coeff import expanded_cost_scope
    from encode_cli import NativeCPU
    from codec_aligned import edge_pad,visible_pixels,codec
    from rolling_refs import selected_header
    root=Path(__file__).parent
    ap=private_module(SimpleNamespace(__file__=str(root/'research/g06f/f01/adaptive_partition.py')),'expanded_inter_partition')
    Native,prior,header,encoder=adapter(8,NativeCPU,codec.prior,selected_header,ap.encode_frame)
    native=Native(paths['native'],INTERNAL,max_frames=4,qindex=8,lane_cpu=0);native.max_frames=8;native.rd_lambda*=128
    a.out.mkdir(mode=0o700)
    owner=wide_owner(120,fixed=True)
    sink=StreamOutput(a.out/'encoded',width=WIDTH,height=HEIGHT,fps=FPS,frames=8,packet_cap=PACKET_CAP,context=dict(scope='expanded32 rolling motion diagnostic CPU anchor/motion/entropy; GPU AC',qindex=8,rd_scale=128,formal_authority=False))
    try:
        with exclusive():
            gpu_idle()
            with score_scope(a.cubin,a.spec) as score:
                with expanded_scope(native,encoder,a.spec,a.lib,32,255,inter=True) as proj,entropy_scope(c['entropy_pin'],encoder) as entropy,patch.object(native,'score_candidates',score,create=True):
                    if a.coeff is not None:need(digest_file(a.coeff)=='af3f8a1c64b6047166cc3fba5a245443f3eac55558ef6c8b6e3c21bb159ed04d','expanded coeff pin')
                    with (expanded_cost_scope(a.coeff,encoder,a.spec) if a.coeff is not None else nullcontext()) as cost,src.open('rb') as f:
                        receipt=encode_stream(f,sink,frames=8,native=native,owner=owner,prior=prior,selected_header=header,encode_frame=encoder,edge_pad=edge_pad,visible_pixels=visible_pixels,expected_source_sha256=c['normalized_sha256'])
                        if cost is not None:receipt['expanded_cost']=cost.finish()
                    ce=entropy.finish(8)
                stats=score.finish()
            gpu_idle()
        need(proj['key_anchors']>0 and proj['inter_anchors']>0 and proj['projections']==proj['key_anchors']+proj['inter_anchors'],'expanded inter coverage')
        pin_files(c['assets']);stable_limits(before,cgroup(),cpus=(0,))
        sink.context.update(receipt,projection=proj,gpu=stats,native_entropy=ce,context_destroyed=True,cubin_sha256=digest_file(a.cubin),manifest_sha256=digest_file(a.manifest))
        r=sink.seal(ffmpeg=str(paths['ffmpeg']),ffprobe=str(paths['ffprobe']),timeout=60)
        print(json.dumps({k:r[k] for k in ('frames','keys','dual_decoder_exact','ivf_sha256','recon_sha256')},sort_keys=True),flush=True)
    except BaseException:
        sink.abort();owner.abort();raise
if __name__=='__main__':main()
