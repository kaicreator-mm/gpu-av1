"""Controlled fast inter witness; unchanged strong12 key and rate policy."""
import argparse,io,json,os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from hashlib import sha256
from schedule_portfolio import need
from stream_output import StreamOutput,digest_file
from expanded_dual import config,read_exact,BASE_REPORT
from expanded_source import SOURCE,verify_source
from expanded_scene import inspect,CUT8
from scene_fast_windows import window,open_window
from schedule_portfolio import digest
from expanded_executor import verify_compute,verify_native
from expanded_fast import fast_scope
from expanded_fast_dc import dc_scope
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
    def __init__(self,*args,expected_key=None,prefix=(),**kw):
        self.expected_key=expected_key;self.prefix=prefix;self.checked=0
        need(len(prefix) in (0,8),'fast distinct prefix extent')
        super().__init__(*args,**kw)
    def append_committed(self,index,packet,recon,key,*,evidence=None):
        if index==0:
            need(key is True,'fast distinct key')
            if self.expected_key is not None:
                need((sha256(packet).hexdigest(),sha256(recon).hexdigest())==self.expected_key,'fast distinct key drift')
        if index<len(self.prefix):
            row=self.prefix[index]
            need(row['index']==index and row['key']==key and row['bits']==len(packet)*8 and row['packet_sha256']==sha256(packet).hexdigest() and row['recon_sha256']==sha256(recon).hexdigest(),'fast distinct prefix drift')
            self.checked+=1
        super().append_committed(index,packet,recon,key,evidence=evidence)
        self.ledger.flush()

def main():
    p=argparse.ArgumentParser();p.add_argument('--manifest',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();a.gop=1;a.motion_only=False;a.strong12=True;a.inter_feedback=True;a.inter_min_scale=128;before=cgroup();check_limits(before)
    c=config(a.manifest);inventory=verify_source();scene=inspect()
    need([z['index'] for z in scene['cuts']]==[123,248],'pinned scene cut witness')
    s=window(2);n=s['frames'];key_scale=s['key_scale'];expected=s['segment_sha256']
    d=Path(__file__).resolve().parent/'scene-fast-dc/encoded'
    need(digest_file(d/'report.json')=='75ee65bbdc5df2c90c8ccfdd896799f702b46a5a62a226cfc2f9689ff1be3dc3' and digest_file(d/'frames.jsonl')=='7b3abed5da7179ebd65839575f79a3ac02e1ee23ade4911120d107f607f5499f','DC full prefix pins')
    pr=json.loads((d/'report.json').read_text());rows=[json.loads(l) for l in (d/'frames.jsonl').read_text().splitlines()]
    need(pr['frames']==8 and pr['dual_decoder_exact'] is True and pr['product_qualified'] is False and pr['context']['source_sha256']==CUT8 and len(rows)==8,'DC full prefix identity')
    expected_key=(rows[0]['packet_sha256'],rows[0]['recon_sha256'])
    paths=pin_files(c['assets']);p={k:Path(v['path']) for k,v in c['expanded'].items()};spec=p['spec'].parent
    import encode_cli
    from encode_cli import NativeCPU
    from codec_aligned import edge_pad,visible_pixels,codec
    from rolling_refs import selected_header
    ap=private_module(SimpleNamespace(__file__=str(Path(__file__).parent/'research/g06f/f01/adaptive_partition.py')),'distinct_rolling_rate')
    Native,prior,header,encoder=adapter(8,NativeCPU,codec.prior,selected_header,ap.encode_frame)
    with patch.dict(os.environ,{'GPU_AV1_CPU_PROJECTION':'avx2'}):native=Native(paths['native'],INTERNAL,max_frames=4,qindex=8,lane_cpu=0)
    native.max_frames=n;native.rd_lambda*=128;base=native.rd_lambda
    owner=wide_owner(120,fixed=True);a.out.mkdir(mode=0o700)
    sink=KeyWitness(a.out/'encoded',expected_key=expected_key,prefix=rows,width=WIDTH,height=HEIGHT,fps=FPS,frames=n,packet_cap=PACKET_CAP,context=dict(scope='scene cut123 full117 DC early exit diagnostic',scene_window=s,cli_manifest_id=digest(c),scene_inventory=scene,single_ticket=not a.motion_only,qindex=8,rd_scale=128,key_rd_scale=key_scale,inter_feedback=a.inter_feedback,inter_min_scale=a.inter_min_scale,portfolio_mode='strong12' if a.strong12 else 'legacy',source_segment=s,formal_authority=False,cubin_sha256=digest_file(p['cubin'])))
    applied=[];feedback_receipts=[];fast_receipts=[];partition_receipts=[];dc_receipts=[]
    from expanded_key_rate import feedback_scope
    try:
        with exclusive():
            gpu_idle()
            with expanded_scope(native,encoder,spec,p['projection'],32,255,inter=True,anchor_lib=p['anchor'],validate_lib=p['validator']) as proj,entropy_scope(c['entropy_pin'],encoder) as entropy:
                with wave_scope(p['cubin'],spec,encoder.__globals__['ac'].validate_coeff) as wave,expanded_cost_scope(p['coeff'],encoder,spec,bridge=p['cost_bridge']) as cost:
                    motion=Motion(wave,native,owner,n)
                    with patch.multiple(native,create=True,frontier_enabled=True,motion_trials=True,submit_score_wave=wave.submit,consume_score_wave=wave.consume,partition_motion_gpu=motion.motion,partition_search=motion.search,refine_partition_gpu=motion.refine),leaf_scope(native,True) as leaf,(portfolio_scope(native,encoder,'strong12') if a.strong12 else nullcontext()) as portfolio:
                        def selected(raw,index,provider,*args,**kw):
                            need(index==len(applied) and provider is native and native.rd_lambda==base,'distinct rolling RD sequence')
                            scale=key_scale if index==0 else 128
                            native.rd_lambda=base*scale/128
                            try:
                                if a.inter_feedback and index>0:
                                    native.rd_lambda=base/128
                                    with fast_scope(native,encoder,single=not a.motion_only) as fast,dc_scope(native,encoder,frame_index=index) as dc,partition_scope(native,encoder,frame_index=index) as partition,feedback_scope(native,encoder,raw,frame_index=index,reference=kw['reference'],initial_scale=512,target=352000,min_scale=a.inter_min_scale) as feedback:
                                        result=wave.encode(encoder,raw,index,provider,*args,**kw)
                                    feedback_receipts.append(dict(index=index,**feedback.finish()));fast_receipts.append(dict(index=index,**fast));partition_receipts.append(dict(index=index,**partition));dc_receipts.append(dict(index=index,**dc))
                                    applied.append(0)
                                else:
                                    with (patch.dict(encoder.__globals__,{'d01_portfolio':None}) if a.gop==0 else nullcontext()):
                                        result=wave.encode(encoder,raw,index,provider,*args,**kw)
                                    applied.append(scale)
                                return result
                            finally:native.rd_lambda=base
                        with open_window(s) as f:receipt=encode_stream(f,sink,frames=n,native=native,owner=owner,prior=prior,selected_header=header,encode_frame=selected,edge_pad=edge_pad,visible_pixels=visible_pixels,device=motion,expected_source_sha256=expected)
                    receipt['portfolio']=portfolio;receipt['expanded_leaf']=leaf;receipt['expanded_cost']=cost.finish();stats=wave.finish(n)
                en=entropy.finish(n)
            gpu_idle()
        need(applied==[key_scale]+[0]*(n-1) and len(feedback_receipts)==len(dc_receipts)==n-1 and sink.checked==8 and native.rd_lambda==base,'distinct rolling applied policy')
        stable_limits(before,cgroup());need(verify_source()==inventory and inspect()==scene,'scene source drift')
        sink.context.update(receipt,projection=proj,gpu=stats,native_entropy=en,context_destroyed=True,applied_rd=applied,feedback=feedback_receipts,fast=fast_receipts,partition_search=partition_receipts,expected_key=expected_key,dc_search=dc_receipts,exact_prefix_frames=sink.checked)
        from wide_pipeline import exclusive_json
        exclusive_json(a.out/'preseal-compute.json',dict(status='UNSEALED_COMPUTE_ONLY',formal_authority=False,context=sink.context))
        need(len(partition_receipts)==n-1 and sum(r['pruned'] for r in partition_receipts)>0,'actual partition pruning')
        need(len(dc_receipts)==n-1 and sum(z['removed_tickets'] for z in dc_receipts)>0,'actual DC early exit');verify_compute(sink.context,n,expected,scene_window=s);verify_native(sink.context,c['expanded'])
        r=sink.seal(ffmpeg=str(paths['ffmpeg']),ffprobe=str(paths['ffprobe']),timeout=60)
        print(json.dumps({k:r[k] for k in ('frames','keys','dual_decoder_exact','ivf_sha256','recon_sha256')},sort_keys=True),flush=True)
    except BaseException:sink.abort();owner.abort();raise
if __name__=='__main__':main()
