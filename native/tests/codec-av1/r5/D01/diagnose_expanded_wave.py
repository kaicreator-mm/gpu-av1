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
from expanded_wave import wave_scope
from persistent_entropy import entropy_scope
from panel_host import exclusive,gpu_idle,cgroup,check_limits,stable_limits

def main():
    p=argparse.ArgumentParser()
    for k in ('manifest','spec','lib','cubin','out'):p.add_argument('--'+k,type=Path,required=True)
    p.add_argument('--coeff',type=Path,required=True)
    p.add_argument('--cubin-sha256',required=True)
    p.add_argument('--anchor-lib',type=Path)
    p.add_argument('--anchor-sha256')
    p.add_argument('--leaf-reuse',action='store_true')
    p.add_argument('--resident-motion',action='store_true')
    p.add_argument('--full-gop',action='store_true')
    p.add_argument('--prefix-ledger',type=Path)
    p.add_argument('--validate-lib',type=Path)
    p.add_argument('--validate-sha256')
    p.add_argument('--cost-bridge',type=Path)
    p.add_argument('--cost-bridge-sha256')
    a=p.parse_args();before=cgroup();check_limits(before,cpus=(0,))
    c=json.loads(a.manifest.read_text());paths=pin_files(c['assets']);src=Path(c['source'])
    frames=120 if a.full_gop else 8
    need(c['frames']==frames and c['provenance']=='owner_supplied_nonholdout' and src.stat().st_size==frames*FRAME and digest_file(src)==c['normalized_sha256']==c['source_sha256'],'expanded inter source scope')
    from expanded_gop_witness import WitnessOutput,load_prefix,FULL_SOURCE,PREFIX_SOURCE
    from hashlib import sha256
    prefix=None
    if a.full_gop:
        need(a.resident_motion and a.leaf_reuse and a.anchor_lib is not None and a.prefix_ledger is not None and c['normalized_sha256']==FULL_SOURCE,'expanded full GOP admission')
        with src.open('rb') as f:need(sha256(f.read(8*FRAME)).hexdigest()==PREFIX_SOURCE,'expanded full GOP prefix source')
        prefix=load_prefix(a.prefix_ledger)
    else:need(a.prefix_ledger is None,'unexpected prefix ledger')
    need(digest_file(a.cubin)==a.cubin_sha256 and digest_file(a.lib)=='104891ebc87131838f603bcc8f4f217284f212f157e48a3d90c59af3194725bd','expanded provider pin')
    need((a.anchor_lib is None and a.anchor_sha256 is None) or (a.anchor_lib is not None and digest_file(a.anchor_lib)==a.anchor_sha256),'fused anchor pin')
    need(not a.leaf_reuse or a.anchor_lib is not None,'expanded leaf requires fused anchor')
    need(not a.resident_motion or a.leaf_reuse,'expanded resident motion requires leaf reuse')
    from expanded_leaf import leaf_scope
    from expanded_motion import Motion
    need((a.validate_lib is None and a.validate_sha256 is None) or (a.resident_motion and a.validate_lib is not None and digest_file(a.validate_lib)==a.validate_sha256),'expanded native validator pin/scope')
    need((a.cost_bridge is None and a.cost_bridge_sha256 is None) or (a.validate_lib is not None and a.cost_bridge is not None and digest_file(a.cost_bridge)==a.cost_bridge_sha256),'expanded cost bridge pin/scope')
    import encode_cli
    from contextlib import nullcontext
    from expanded_coeff import expanded_cost_scope
    from encode_cli import NativeCPU
    from codec_aligned import edge_pad,visible_pixels,codec
    from rolling_refs import selected_header
    root=Path(__file__).parent
    ap=private_module(SimpleNamespace(__file__=str(root/'research/g06f/f01/adaptive_partition.py')),'expanded_inter_partition')
    Native,prior,header,encoder=adapter(8,NativeCPU,codec.prior,selected_header,ap.encode_frame)
    native=Native(paths['native'],INTERNAL,max_frames=4,qindex=8,lane_cpu=0);native.max_frames=frames;native.rd_lambda*=128
    a.out.mkdir(mode=0o700)
    owner=wide_owner(120,fixed=True)
    sink=(WitnessOutput if a.full_gop else StreamOutput)(a.out/'encoded',**({'prefix':prefix} if a.full_gop else {}),width=WIDTH,height=HEIGHT,fps=FPS,frames=frames,packet_cap=PACKET_CAP,context=dict(scope='expanded32 resident cross-motion wave diagnostic CPU anchor/motion/entropy; GPU AC',qindex=8,rd_scale=128,formal_authority=False))
    try:
        with exclusive():
            gpu_idle()
            with expanded_scope(native,encoder,a.spec,a.lib,32,255,inter=True,anchor_lib=a.anchor_lib,validate_lib=a.validate_lib) as proj,entropy_scope(c['entropy_pin'],encoder) as entropy:
                need(digest_file(a.coeff)=='af3f8a1c64b6047166cc3fba5a245443f3eac55558ef6c8b6e3c21bb159ed04d','expanded coeff pin')
                with wave_scope(a.cubin,a.spec,encoder.__globals__['ac'].validate_coeff) as wave,expanded_cost_scope(a.coeff,encoder,a.spec,bridge=a.cost_bridge) as cost:
                    motion=Motion(wave,native,owner,frames) if a.resident_motion else None
                    extra=dict(partition_motion_gpu=motion.motion,partition_search=motion.search,refine_partition_gpu=motion.refine) if motion else {}
                    with patch.multiple(native,create=True,frontier_enabled=True,motion_trials=True,submit_score_wave=wave.submit,consume_score_wave=wave.consume,**extra),leaf_scope(native,a.leaf_reuse) as leaf:
                        def selected(raw,index,provider,*args,**kwargs):
                            return wave.encode(encoder,raw,index,provider,*args,**kwargs)
                        with src.open('rb') as f:
                            receipt=encode_stream(f,sink,frames=frames,native=native,owner=owner,prior=prior,selected_header=header,encode_frame=selected,edge_pad=edge_pad,visible_pixels=visible_pixels,device=motion,expected_source_sha256=c['normalized_sha256'])
                    if leaf is not None:receipt['expanded_leaf']=leaf
                    receipt['expanded_cost']=cost.finish();stats=wave.finish(frames)
                ce=entropy.finish(frames)
            gpu_idle()
        need(proj['key_anchors']>0 and proj['inter_anchors']>0 and proj['projections']==proj['key_anchors']+proj['inter_anchors'],'expanded inter coverage')
        pin_files(c['assets']);stable_limits(before,cgroup(),cpus=(0,))
        sink.context.update(receipt,projection=proj,gpu=stats,native_entropy=ce,context_destroyed=True,cubin_sha256=digest_file(a.cubin),manifest_sha256=digest_file(a.manifest))
        r=sink.seal(ffmpeg=str(paths['ffmpeg']),ffprobe=str(paths['ffprobe']),timeout=60)
        if not a.full_gop:need(r['ivf_sha256']=='4a5827b1e30f788e693a350bfeae7178c45b0945ab0584a153217bbf9ae47002' and r['recon_sha256']=='92cf791f96c91a36fbef5bd5a2575f289bd91c0717217957021523ac82b9faa6','expanded wave prior exact parity')
        print(json.dumps({k:r[k] for k in ('frames','keys','dual_decoder_exact','ivf_sha256','recon_sha256')},sort_keys=True),flush=True)
    except BaseException:
        sink.abort();owner.abort();raise
if __name__=='__main__':main()
