"""Complete pinned complex GOP fast-inter diagnostic, with exact eight-frame prefix."""
import argparse,io,json,os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from hashlib import sha256
from schedule_portfolio import need
from stream_output import StreamOutput,digest_file
from expanded_dual import config
from scene_split_windows import window,prefix,open_window,binding,ANCHOR,ANCHOR_PIN
from expanded_anchor_dc import AnchorDC32
from expanded_fast_dc import dc_scope
from schedule_portfolio import digest
from expanded_dual import inherited_lease
from expanded_executor import verify_compute,verify_native
from expanded_fast import fast_scope
from expanded_fast_partition import partition_scope
from wide_pair import pin_files
from wide_reference import INTERNAL,wide_owner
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
STRONG_PACKET='e7e8492bacee61ed4c6d5cf6568d8818ca5b49f12db56f73cba81b655d377b98'
STRONG_RECON='5d0dbcbd4650d2c744b519643b8c1956dbac080f3ad40dcbca2f7222f2f6ba92'
from expanded_portfolio import portfolio_scope
from contextlib import nullcontext

class KeyWitness(StreamOutput):
    def __init__(self,*args,prefix,**kw):
        need(3<=len(prefix)<=120,'scene full witness extent')
        self.prefix=prefix;self.checked=0
        super().__init__(*args,**kw)
    def append_committed(self,index,packet,recon,key,*,evidence=None):
        if index<len(self.prefix):
            a=self.prefix[index]
            need(a['index']==index and a['key']==key and a['bits']==len(packet)*8 and a['packet_sha256']==sha256(packet).hexdigest() and a['recon_sha256']==sha256(recon).hexdigest(),'scene exact prefix')
            self.checked+=1
        super().append_committed(index,packet,recon,key,evidence=evidence)
        self.ledger.flush()

def run_window(c,out,i,cpu,*,capacity4=False):
    need(type(capacity4) is bool,'explicit capacity lane')
    if capacity4:
        from scene_capacity4_windows import window,prefix,open_window,binding
    else:
        from scene_split_windows import window,prefix,open_window,binding
    inherited_lease();s=window(i);n=s['frames'];expected=s['segment_sha256'];key_scale=s['key_scale']
    need(cpu==s['cpu'] and os.sched_getaffinity(0)=={cpu} and os.environ.get('R5_D01_SCENE_FAST')==binding(c),'scene worker admission')
    before=cgroup();check_limits(before,cpus=(cpu,));rows=prefix(i);dc36=i in (2,3)
    if dc36:need(digest_file(ANCHOR)==ANCHOR_PIN,'scene DC36 anchor pin')
    paths=pin_files(c['assets']);p={k:Path(v['path']) for k,v in c['expanded'].items()};spec=p['spec'].parent
    import encode_cli
    from encode_cli import NativeCPU
    from codec_aligned import edge_pad,visible_pixels,codec
    from rolling_refs import selected_header
    ap=private_module(SimpleNamespace(__file__=str(Path(__file__).parent/'research/g06f/f01/adaptive_partition.py')),'distinct_rolling_rate')
    Native,prior,header,encoder=adapter(8,NativeCPU,codec.prior,selected_header,ap.encode_frame)
    with patch.dict(os.environ,{'GPU_AV1_CPU_PROJECTION':'avx2'}):native=Native(paths['native'],INTERNAL,max_frames=4,qindex=8,lane_cpu=cpu)
    native.max_frames=n;native.rd_lambda*=128;base=native.rd_lambda
    owner=wide_owner(120,fixed=True);out.mkdir(mode=0o700)
    sink=KeyWitness(out/'encoded',prefix=rows,width=WIDTH,height=HEIGHT,fps=FPS,frames=n,packet_cap=PACKET_CAP,context=dict(scope='scene split155 window',native_dc36=dc36,anchor_dc36_sha256=ANCHOR_PIN if dc36 else None,scene_window=s,cli_manifest_id=digest(c),single_ticket=True,qindex=8,rd_scale=128,key_rd_scale=key_scale,inter_feedback=True,inter_min_scale=128,portfolio_mode='strong12',formal_authority=False,cubin_sha256=digest_file(p['cubin'])))
    applied=[];feedback_receipts=[];fast_receipts=[];partition_receipts=[];dc_receipts=[]
    from expanded_key_rate import feedback_scope
    try:
        if True:
            with (patch('expanded_anchor.Anchor32',AnchorDC32) if dc36 else nullcontext()),expanded_scope(native,encoder,spec,p['projection'],32,255,inter=True,anchor_lib=ANCHOR if dc36 else p['anchor'],validate_lib=p['validator']) as proj,entropy_scope(c['entropy_pin'],encoder) as entropy:
                with wave_scope(p['cubin'],spec,encoder.__globals__['ac'].validate_coeff) as wave,expanded_cost_scope(p['coeff'],encoder,spec,bridge=p['cost_bridge']) as cost:
                    motion=Motion(wave,native,owner,n)
                    with patch.multiple(native,create=True,frontier_enabled=True,motion_trials=True,submit_score_wave=wave.submit,consume_score_wave=wave.consume,partition_motion_gpu=motion.motion,partition_search=motion.search,refine_partition_gpu=motion.refine),leaf_scope(native,True) as leaf,portfolio_scope(native,encoder,'strong12') as portfolio:
                        def selected(raw,index,provider,*args,**kw):
                            need(index==len(applied) and provider is native and native.rd_lambda==base,'distinct rolling RD sequence')
                            scale=key_scale if index==0 else 128
                            native.rd_lambda=base*scale/128
                            try:
                                if index>0:
                                    native.rd_lambda=base/128
                                    with fast_scope(native,encoder,single=True) as fast,(dc_scope(native,encoder,frame_index=index) if dc36 else nullcontext()) as dc,partition_scope(native,encoder,frame_index=index) as partition,feedback_scope(native,encoder,raw,frame_index=index,reference=kw['reference'],initial_scale=512,target=352000,min_scale=128) as feedback:
                                        result=wave.encode(encoder,raw,index,provider,*args,**kw)
                                    feedback_receipts.append(dict(index=index,**feedback.finish()));fast_receipts.append(dict(index=index,**fast));partition_receipts.append(dict(index=index,**partition))
                                    if dc36:dc_receipts.append(dict(index=index,**dc))
                                    applied.append(0)
                                else:
                                    with (patch.dict(encoder.__globals__,{'d01_portfolio':None}) if i==0 else nullcontext()):
                                        result=wave.encode(encoder,raw,index,provider,*args,**kw)
                                    applied.append(scale)
                                return result
                            finally:native.rd_lambda=base
                        with open_window(s) as f:receipt=encode_stream(f,sink,frames=n,native=native,owner=owner,prior=prior,selected_header=header,encode_frame=selected,edge_pad=edge_pad,visible_pixels=visible_pixels,device=motion,expected_source_sha256=expected)
                    receipt['portfolio']=portfolio;receipt['expanded_leaf']=leaf;receipt['expanded_cost']=cost.finish();stats=wave.finish(n)
                en=entropy.finish(n)
        need(applied==[key_scale]+[0]*(n-1) and len(feedback_receipts)==len(fast_receipts)==n-1 and sink.checked==len(rows) and native.rd_lambda==base,'distinct rolling applied policy')
        stable_limits(before,cgroup(),cpus=(cpu,))
        sink.context.update(receipt,projection=proj,gpu=stats,native_entropy=en,context_destroyed=True,applied_rd=applied,feedback=feedback_receipts,fast=fast_receipts,partition_search=partition_receipts,exact_prefix_frames=sink.checked,dc_search=dc_receipts)
        from wide_pipeline import exclusive_json
        exclusive_json(out/'preseal-compute.json',dict(status='UNSEALED_COMPUTE_ONLY',formal_authority=False,context=sink.context))
        need(len(partition_receipts)==n-1 and sum(r['pruned'] for r in partition_receipts)>0,'actual partition pruning')
        verify_compute(sink.context,n,expected,scene_window=s,native_dc36=dc36,split_key155=True,split_capacity4=capacity4);verify_native(sink.context,c['expanded'])
        r=sink.seal(ffmpeg=str(paths['ffmpeg']),ffprobe=str(paths['ffprobe']),timeout=60)
        return r
    except BaseException:sink.abort();owner.abort();raise
