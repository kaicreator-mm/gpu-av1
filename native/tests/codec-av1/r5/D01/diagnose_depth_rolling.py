"""Bounded mixed key-depth/inter rolling witness with one CUDA context."""
import argparse,io,json,os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from hashlib import sha256
from schedule_portfolio import need
from stream_output import StreamOutput,digest_file
from expanded_dual import config
from expanded_source import SOURCE,segment,verify_source,PREFIXES
from expanded_executor import verify_native,PINS,ENTROPY
from expanded_score import Score32
from expanded_intra_tx import intra_depth_scope
from expanded_leaf import verify_leaf
from wide_pair import pin_files
from wide_reference import INTERNAL,VISIBLE,wide_owner
from wide_gop import FRAME,WIDTH,HEIGHT,FPS
from wide_persistent import encode_stream,PACKET_CAP
from wide_quantizer import adapter,private_module
from expanded_residual import expanded_scope
from expanded_wave import wave_scope
from expanded_coeff import expanded_cost_scope
from expanded_motion import Motion
from expanded_leaf import leaf_scope
from persistent_entropy import entropy_scope
from panel_host import exclusive,gpu_idle,cgroup,check_limits,stable_limits

KEY_PACKET='6c30ec0684147ef57f03ae3ba229dd384f986ab97fe190c6865739b603cf49fe'
KEY_RECON='6e7942bb2e45ea0acb4ac81ef6a1a941f9860129cdff4b5a596374c2fd16227d'
STRONG_PACKET='b6367678598ebcfa013617e852ab25fe81036fec6e1c09b8bdc80a70ccd48d16'
STRONG_RECON='3113d8e86b1b2ce64b6b8fd8cc19a023e3546c8886b41fc7c458e29bc82436b4'
from expanded_portfolio import portfolio_scope
from contextlib import nullcontext

class KeyWitness(StreamOutput):
    def __init__(self,*args,strong=False,**kw):
        need(type(strong) is bool,'strong witness scope')
        self.key_hashes=(STRONG_PACKET,STRONG_RECON) if strong else (KEY_PACKET,KEY_RECON)
        super().__init__(*args,**kw)
    def append_committed(self,index,packet,recon,key,*,evidence=None):
        if index==0:
            need(key is True and (sha256(packet).hexdigest(),sha256(recon).hexdigest())==self.key_hashes,'distinct rolling key witness drift')
        super().append_committed(index,packet,recon,key,evidence=evidence)
        self.ledger.flush()

def main():
    p=argparse.ArgumentParser();p.add_argument('--manifest',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();a.inter_feedback=True;a.strong12=True;a.inter_min_scale=128;before=cgroup();check_limits(before)
    c=config(a.manifest);inventory=verify_source();s=segment(2);n=8
    with SOURCE.open('rb') as f:
        f.seek(s['first']*FRAME);raw=f.read(n*FRAME)
    expected=PREFIXES[2];need(len(raw)==n*FRAME and sha256(raw).hexdigest()==expected,'distinct rolling prefix pin')
    paths=pin_files(c['assets']);p={k:Path(v['path']) for k,v in c['expanded'].items()};spec=p['spec'].parent
    import encode_cli
    from encode_cli import NativeCPU
    from codec_aligned import edge_pad,visible_pixels,codec
    from rolling_refs import selected_header
    ap=private_module(SimpleNamespace(__file__=str(Path(__file__).parent/'research/g06f/f01/adaptive_partition.py')),'distinct_rolling_rate')
    Native,prior,header,encoder=adapter(8,NativeCPU,codec.prior,selected_header,ap.encode_frame)
    with patch.dict(os.environ,{'GPU_AV1_CPU_PROJECTION':'avx2'}):native=Native(paths['native'],INTERNAL,max_frames=4,qindex=8,lane_cpu=0)
    native.max_frames=n;native.rd_lambda*=128;base=native.rd_lambda
    original_entropy=encoder.__globals__['ac'].entropy
    key_prior=SimpleNamespace(seq=prior.seq,obu=prior.obu,header=lambda q,levels,cdef,restoration,depth:prior.header(q,levels,cdef,restoration,True))
    owner=wide_owner(120,fixed=True);a.out.mkdir(mode=0o700)
    sink=KeyWitness(a.out/'encoded',strong=a.strong12,width=WIDTH,height=HEIGHT,fps=FPS,frames=n,packet_cap=PACKET_CAP,context=dict(scope='distinct GOP2 first8 intra depth key768 inter feedback128',qindex=8,rd_scale=128,key_rd_scale=768,inter_feedback=a.inter_feedback,inter_min_scale=a.inter_min_scale,portfolio_mode='strong12' if a.strong12 else 'legacy',source_segment=s,formal_authority=False,cubin_sha256=digest_file(p['cubin'])))
    applied=[];feedback_receipts=[];key_depth={};key_score={}
    from expanded_key_rate import feedback_scope
    try:
        with exclusive():
            gpu_idle()
            with expanded_scope(native,encoder,spec,p['projection'],32,255,inter=True,anchor_lib=p['anchor'],validate_lib=p['validator']) as proj,entropy_scope(c['entropy_pin'],encoder) as entropy:
                with wave_scope(p['cubin'],spec,encoder.__globals__['ac'].validate_coeff) as wave,expanded_cost_scope(p['coeff'],encoder,spec,bridge=p['cost_bridge']) as cost:
                    motion=Motion(wave,native,owner,n)
                    score=Score32(wave.d,wave.scans)
                    with patch.multiple(native,create=True,frontier_enabled=True,motion_trials=True,submit_score_wave=wave.submit,consume_score_wave=wave.consume,partition_motion_gpu=motion.motion,partition_search=motion.search,refine_partition_gpu=motion.refine),leaf_scope(native,True) as leaf,(portfolio_scope(native,encoder,'strong12') if a.strong12 else nullcontext()) as portfolio:
                        def selected(raw,index,provider,*args,**kw):
                            need(index==len(applied) and provider is native and native.rd_lambda==base,'distinct rolling RD sequence')
                            scale=768 if index==0 else 128
                            native.rd_lambda=base*scale/128
                            try:
                                if index==0:
                                    def key(raw,index,provider,*args,**kw):
                                        with patch.multiple(native,frontier_enabled=False,motion_trials=False,d01_byte_pixels=False,d01_leaf_reuse=None,d01_leaf_metadata=None),patch.object(encoder.__globals__['ac'],'entropy',original_entropy),intra_depth_scope(native,encoder,score) as depth:
                                            r=encoder(raw,index,provider,*args,intra_tx=True,**kw)
                                        key_depth.update(depth);key_depth['selected_splits']=sum(r[2]['tx_splits'])
                                        key_score.update(score.finish())
                                        need(key_depth['selected_splits']==169,'qualified key split witness')
                                        return r
                                    result=wave.encode(key,raw,index,provider,*args,**kw)
                                    applied.append(scale)
                                elif a.inter_feedback and index>0:
                                    native.rd_lambda=base/128
                                    with feedback_scope(native,encoder,raw,frame_index=index,reference=kw['reference'],initial_scale=512,target=352000,min_scale=a.inter_min_scale) as feedback:
                                        result=wave.encode(encoder,raw,index,provider,*args,**kw)
                                    feedback_receipts.append(dict(index=index,**feedback.finish()))
                                    applied.append(0)
                                else:
                                    result=wave.encode(encoder,raw,index,provider,*args,**kw)
                                    applied.append(scale)
                                return result
                            finally:native.rd_lambda=base
                        with io.BytesIO(raw) as f:receipt=encode_stream(f,sink,frames=n,native=native,owner=owner,prior=key_prior,selected_header=header,encode_frame=selected,edge_pad=edge_pad,visible_pixels=visible_pixels,device=motion,expected_source_sha256=expected)
                    receipt['portfolio']=portfolio;receipt['expanded_leaf']=leaf;receipt['expanded_cost']=cost.finish();stats=wave.finish(n,dependent_key_launches=key_score['calls'])
                en=entropy.finish(n-1)
            gpu_idle()
        need(applied==[768]+[0 if a.inter_feedback else 128]*7 and len(feedback_receipts)==(7 if a.inter_feedback else 0) and native.rd_lambda==base,'distinct rolling applied policy')
        stable_limits(before,cgroup());need(verify_source()==inventory,'distinct rolling source drift')
        sink.context.update(receipt,projection=proj,gpu=stats,native_entropy=en,context_destroyed=True,applied_rd=applied,feedback=feedback_receipts)
        x=sink.context;x.update(key_depth=key_depth,key_score=key_score,key_entropy='reference_arithmetic')
        from wide_pipeline import exclusive_json
        exclusive_json(a.out/'preseal-compute.json',dict(status='UNSEALED_COMPUTE_ONLY',formal_authority=False,context=x))
        g=x['gpu'];m=g['resident_motion'];f=proj['fused_anchor'];cc=x['expanded_cost'];leaf=x['expanded_leaf']
        need(x['frames']==n and x['source_sha256']==expected and x['inter_frames']==n-1 and x['context_destroyed'] is True and x['formal_authority'] is False,'mixed depth identity')
        need(0<x['wall_ns'] and 0<x['peak_cpb_bits']<=12000000 and 0<x['peak_decoder_pool']<=10,'mixed depth timing')
        need(g['frames']==n and g['source_upload_bytes']==n*len(edge_pad(raw[:FRAME],VISIBLE)) and 0<g['expanded_candidates']<=g['candidates']<=18*g['waves'] and g['groups']>g['waves'] and g['dependent_key_launches']==key_score['calls']==9330,'mixed depth physical score')
        need(key_depth['candidates']==key_depth['child_transforms']+7290==key_score['calls'] and key_depth['selected_splits']==169 and key_depth['child_trials']==510,'mixed depth causal child coverage')
        need(m['motion']['frames']==m['motion']['fractional']['frames']==n-1 and m['epoch']['published']==n and m['epoch']['active'] is None and m['motion']['active'] is False,'mixed depth epoch')
        need(proj['prefix']==32 and proj['ac_cap']==255 and proj['library_sha256']==PINS['projection'] and f['library_sha256']==PINS['anchor'] and proj['projections']==f['calls']==proj['key_anchors']+proj['inter_anchors'] and proj['key_anchors']==key_depth['candidates'],'mixed depth anchor')
        need(leaf==verify_leaf(leaf['leaf_reuse'],leaf['metadata']) and leaf['leaf_reuse']['plane_consumers']==proj['inter_anchors'],'mixed depth inter leaf')
        need(cc['library_sha256']==PINS['coeff'] and 0<cc['expanded_calls']<=cc['cost_calls']==cc['compact_rate_calls'] and en['frames']==n-1 and en['library_sha256']==ENTROPY,'mixed depth cost entropy')
        verify_native(x,c['expanded'])
        r=sink.seal(ffmpeg=str(paths['ffmpeg']),ffprobe=str(paths['ffprobe']),timeout=60)
        print(json.dumps({k:r[k] for k in ('frames','keys','dual_decoder_exact','ivf_sha256','recon_sha256')},sort_keys=True),flush=True)
    except BaseException:sink.abort();owner.abort();raise
if __name__=='__main__':main()
