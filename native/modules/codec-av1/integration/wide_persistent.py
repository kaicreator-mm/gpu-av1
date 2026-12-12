"""D01 bounded streaming fixed-GOP120 core; no formal timing authority.
A single codec reference owner and GPU epoch span the group. Only one picture
and the inherited reference slots are retained; packet publication is ordered.
"""
from collections import deque
from fractions import Fraction as F
from hashlib import sha256
from time import monotonic_ns
from schedule_portfolio import need
from wide_reference import INTERNAL,VISIBLE,wide_owner
from wide_gop import FRAME,WIDTH,HEIGHT,FPS
from wide_quantizer import adapter,context,check_scope,private_module
from stream_output import StreamOutput

GOP=120
BITRATE=12000000
PACKET_CAP=BITRATE//240
DECODE=77856768
RATIO=F(22,5)
T=F(WIDTH*HEIGHT,DECODE)

class Timing:
    """Conservative continuous decode/arrival witness, actual slot lineage.
    Keep the previous four packets' stricter legacy window bound as well.
    """
    def __init__(self):
        self.n=0;self.arrival=F(0);self.slots=[None]*8
        self.buffer=deque();self.display=deque();self.window=deque(maxlen=4)
        self.peak_bits=0;self.peak_pool=0
    def admit(self,index,packet,related):
        need(index==self.n,'persistent packet order')
        need(0<len(packet)<=PACKET_CAP,f'persistent packet cap: frame={index} actual_bytes={len(packet)} cap={PACKET_CAP}')
        need(related>128 and F(WIDTH*HEIGHT*15//8,related-128)>=RATIO,'persistent compression ratio')
        bits=8*len(packet);self.window.append(bits)
        need(sum(self.window)<=4*PACKET_CAP*8,'persistent four-picture bit cap')
        removal=F(7,9)+F(index,FPS);presentation=F(7,9)+T+F(index,FPS)
        start=max(self.arrival,removal-1);arrival=start+F(bits,BITRATE)
        need(arrival<=removal and removal+T<=presentation,'persistent decode timing')
        while self.buffer and self.buffer[0][0]<start:self.buffer.popleft()
        self.buffer.append((removal,bits))
        self.peak_bits=max(self.peak_bits,sum(v for _,v in self.buffer))
        need(self.peak_bits<=BITRATE and len(self.buffer)<=40,'persistent CPB bound')
        while self.display and self.display[0][1]<removal:self.display.popleft()
        live={v for v in self.slots if v is not None}|{v for v,_ in self.display}
        self.peak_pool=max(self.peak_pool,len(live)+1)
        need(self.peak_pool<=10,'persistent decoder pool')
        self.display.append((index,presentation));self.arrival=arrival
        return dict(arrival=str(arrival),removal=str(removal),presentation=str(presentation),packet_bytes=len(packet),related_bytes=related)
    def commit(self,index,slots):
        need(index==self.n and len(slots)==8 and all(type(v) is int and 0<=v<=index for v in slots),'persistent slot publication')
        self.slots=list(slots);self.n+=1

def encode_stream(source,sink,*,frames,native,owner,prior,selected_header,encode_frame,edge_pad,visible_pixels,device=None,expected_source_sha256):
    need(1<=frames<=GOP and owner.next_index==0 and owner.max_gop==GOP,'persistent group scope')
    need(native.max_frames>=frames and native.geometry==INTERNAL,'persistent native extent')
    q=native.qindex;seq,_=prior.seq(VISIBLE,False,False);levels=(0,0,0,0,0)
    key_header,_=prior.header(q,levels,None,None,False)
    timing=Timing();source_hash=sha256();previous=None;inter=0;non_last=0;start=monotonic_ns()
    trace=__import__('os').environ.get('R6_A01_TRACE','0')=='1'
    try:
        for i in range(frames):
            if trace: stamps={'frame_start_ns':monotonic_ns()}
            raw=source.read(FRAME);need(type(raw) is bytes and len(raw)==FRAME,'persistent source extent')
            source_hash.update(raw);src=edge_pad(raw,VISIBLE)
            if trace: stamps['input_ready_ns']=monotonic_ns()
            plan=owner.begin(i,src,previous)
            need(plan.key==(i==0),'fixed closed GOP key schedule')
            if trace: stamps['device_stage_begin_ns']=monotonic_ns()
            if device is not None:
                device.begin_frame(i,plan.key,plan.reference)
                device.stage_source(i,src)
            if trace: stamps['encode_begin_ns']=monotonic_ns()
            if plan.key:
                tile,padded,ledger=encode_frame(src,i,native,INTERNAL,visible_height=1080);header=key_header
            else:
                ref=owner.get(i,plan.generation)
                tile,padded,ledger=encode_frame(src,i,native,INTERNAL,reference=ref,rd_zero=True,partition_motion=True,radius=16,half=True,visible_height=1080)
                header,_=selected_header(plan,q,levels,None,None)
                inter+=1;non_last+=int(plan.selected_index!=i-1)
            if trace: stamps['encode_end_ns']=monotonic_ns()
            shown=visible_pixels(padded);published=edge_pad(shown,VISIBLE)
            packet=prior.obu(2,b'')+(seq if i==0 else b'')+header+tile
            proof=timing.admit(i,packet,len(header)+len(tile))
            if trace: stamps['device_publish_begin_ns']=monotonic_ns()
            if device is not None:device.publish_frame(i,published)
            if trace: stamps['device_publish_end_ns']=monotonic_ns()
            slots=owner.publish_selected(plan,published);timing.commit(i,slots)
            if trace: stamps['worker_publish_ready_ns']=monotonic_ns()
            sink.append_committed(i,packet,shown,plan.key,evidence=dict(qindex=q,coeff_context=context(q),generation=owner.generation,slots=slots,
                selected_slot=plan.selected_slot,selected_index=plan.selected_index,refresh_slot=plan.refresh_slot,
                reference_sha256=sha256(plan.reference).hexdigest() if plan.reference is not None else None,timing=proof,
                block_ledger_sha256=__import__('schedule_portfolio').digest(ledger['blocks']),**({'a01_frame_clock':stamps} if trace else {})))
            previous=src
            del ledger,tile,padded,shown,published,packet,raw
        need(source.read(1)==b'' and source_hash.hexdigest()==expected_source_sha256,'persistent source EOF/hash')
        need(owner.next_index==timing.n==frames and owner.active is None,'persistent completion')
        return dict(source_sha256=source_hash.hexdigest(),frames=frames,inter_frames=inter,non_last=non_last,
                    peak_cpb_bits=timing.peak_bits,peak_decoder_pool=timing.peak_pool,wall_ns=monotonic_ns()-start)
    except BaseException:
        owner.abort();raise

def run(source,out,*,frames,assets,context_info,expected_source_sha256,qindex=208,route='rolling-motion',decode_timeout=3600,recon_path=None,lane_cpu=None,batch_score=False,entropy_pin=None,coeff_pin=None,cost_pin=None,resident_score=False,shared_source=False,compact_prediction=False,byte_pixels=False,cpu_projection="reference",motion_trials=False,anchor_reuse=False,leaf_reuse=False,motion_dedup=False,leaf_metadata=False,stream_ordered_io=False,key_rd_scale=1,inter_rd_scale=1):
    """One explicit GOP (possibly final short tail); service owns leases."""
    from key_rd_policy import check_key_rd,KeyRD
    check_key_rd(key_rd_scale,qindex,GOP,inter_rd_scale)
    need(key_rd_scale==1 or route=='rolling-motion' and anchor_reuse and stream_ordered_io,'Q8 key RD provider scope')
    need(type(frames) is int and 2<=frames<=GOP and route in ('rolling-cpu','rolling-sm70','rolling-motion'),'persistent single GOP scope')
    need(type(batch_score) is bool and (not batch_score or route=='rolling-motion'),'persistent batch route')
    need(type(stream_ordered_io) is bool and (not stream_ordered_io or resident_score and route=='rolling-motion'),'ordered IO scope')
    need(type(leaf_metadata) is bool and (not leaf_metadata or leaf_reuse and anchor_reuse),'leaf metadata scope')
    need(type(motion_dedup) is bool and (not motion_dedup or leaf_reuse),'motion dedup scope')
    need(type(leaf_reuse) is bool and (not leaf_reuse or motion_trials),'leaf reuse scope')
    need(type(anchor_reuse) is bool and (not anchor_reuse or byte_pixels),'anchor reuse scope')
    need(type(motion_trials) is bool and (not motion_trials or resident_score and byte_pixels),'motion trials scope')
    need(cpu_projection in ('reference','avx2'),'persistent CPU projection scope')
    need(type(byte_pixels) is bool,'byte pixels scope')
    need(type(compact_prediction) is bool and (not compact_prediction or shared_source),'compact prediction requires shared source')
    need(type(shared_source) is bool and (not shared_source or resident_score),'shared source requires resident score')
    need(type(resident_score) is bool and (not resident_score or batch_score),'resident score requires batch')
    need(coeff_pin is None or cost_pin is None,'exclusive coefficient route')
    check_scope(qindex)
    from wide_pair import pin_files
    from encode_cli import NativeCPU
    from codec_aligned import edge_pad,visible_pixels,codec
    from adaptive_partition import encode_frame
    from rolling_refs import selected_header
    if byte_pixels:
        # Staged and clean-tree layouts both locate the actual selected source
        # explicitly, rather than relying on legacy sys.path precedence.
        from pathlib import Path
        from types import SimpleNamespace
        here=Path(__file__).resolve().parent
        options=[d/'research/g06f/f01/adaptive_partition.py' for d in (here,*here.parents)]
        path=next((p for p in options if p.is_file()),None)
        need(path is not None,'byte pixel source unavailable')
        selected=private_module(SimpleNamespace(__file__=str(path)),'d01_byte_partition')
        encode_frame=selected.encode_frame
        need('d01_byte_pixels' in selected.prepare_candidates.__code__.co_consts,'byte pixel source capability')
    paths=pin_files(assets)
    Native,prior,header,encoder=adapter(qindex,NativeCPU,codec.prior,selected_header,encode_frame)
    # Select the qualified CPU operation by manifest, not ambient process flags.
    from unittest.mock import patch
    import os
    with patch.dict(os.environ,{'GPU_AV1_CPU_PROJECTION':cpu_projection}):
        native=Native(paths['native'],INTERNAL,max_frames=4,qindex=qindex,**({} if lane_cpu is None else dict(lane_cpu=lane_cpu)))
    need(native.hw_projection_variant.id=='cpu.'+('avx2' if cpu_projection=='avx2' else 'scalar')+'.project_ac','actual CPU projection identity')
    # The existing native allocation is fixed at two descriptors. This only
    # extends its logical ordinal guard, not any buffer or concurrent request.
    native.max_frames=frames
    native.d01_byte_pixels=byte_pixels
    native.d01_leaf_metadata=dict(predictions=0,pixel_predictions=0,selected_predictions=0,selected_hashes=0,prefix_checks=0,dense_positions_avoided=0) if leaf_metadata else None
    native.d01_motion_dedup=dict(leaves=0,requested=0,unique=0,avoided=0) if motion_dedup else None
    native.d01_leaf_reuse=dict(leaves=0,snapshots=0,plane_consumers=0,avoided_extractions=0,header_reuses=0) if leaf_reuse else None
    owner=wide_owner(GOP,fixed=True);gpu=None;sink=None;spool=None;binding=None;ordered=None
    try:
        if route!='rolling-cpu':
            from adaptive_gpu import AdaptiveGPU
            from resource_contract import FrameEpoch
            from wide_epoch import rolling_epoch_type
            gpu=AdaptiveGPU(paths['cubin'].read_bytes(),native,wide_motion=route=='rolling-motion',**(dict(wide_motion_batch=True,wide_motion_resident=True,wide_motion_shared=shared_source,wide_motion_compact=compact_prediction,wide_motion_trials=motion_trials) if resident_score else dict(wide_motion_batch=True) if batch_score else {}))
            need(gpu.frontier_enabled==batch_score and not gpu.child_waves_enabled and (gpu.source_frame is not None)==resident_score and gpu.filters is None,'persistent provider scope')
            gpu.epoch=rolling_epoch_type(FrameEpoch)(owner,frames)
            if stream_ordered_io:
                from persistent_stream_io import OrderedIO
                ordered=OrderedIO(gpu)
            if batch_score:
                from wide_frontier_binding import RollingWaveBinding
                binding=RollingWaveBinding(gpu,owner)
                gpu.submit_score_wave=binding.submit;gpu.consume_score_wave=binding.consume
        sink=StreamOutput(out,width=WIDTH,height=HEIGHT,fps=FPS,frames=frames,packet_cap=PACKET_CAP,
            context=dict(context_info,route='wide-persistent-fixed-gop',qindex=qindex,gop=GOP,batch_score=batch_score,resident_score=resident_score,shared_source=shared_source,compact_prediction=compact_prediction,byte_pixels=byte_pixels,cpu_projection=cpu_projection,motion_trials=motion_trials,anchor_reuse=anchor_reuse,leaf_reuse=leaf_reuse,motion_dedup=motion_dedup,leaf_metadata=leaf_metadata,stream_ordered_io=stream_ordered_io,key_rd_scale=key_rd_scale,inter_rd_scale=inter_rd_scale,formal_authority=False))
        target=sink
        if recon_path is not None:
            spool=__import__('pathlib').Path(recon_path).open('xb')
            target=ReconSpool(sink,spool)
        from persistent_entropy import entropy_scope
        from persistent_coeff import coeff_scope
        from persistent_cost import cost_scope
        from persistent_anchor import anchor_scope
        with anchor_scope(anchor_reuse,native,encoder) as anchor, cost_scope(cost_pin,encoder,gpu) as cost, coeff_scope(coeff_pin,encoder) as coeff, entropy_scope(entropy_pin,encoder) as entropy:
            from persistent_host_profile import host_profile
            flag=__import__('os').environ.get('R5_D01_HOST_PROFILE','0')
            need(flag in ('0','1'),'host profile flag')
            with host_profile(flag=='1',encoder,gpu,native) as (selected,profile):
                key_rd=KeyRD(native,key_rd_scale,selected,inter_rd_scale) if key_rd_scale!=1 else None
                receipt=encode_stream(source,target,frames=frames,native=gpu or native,owner=owner,prior=prior,selected_header=header,
                    encode_frame=key_rd or selected,edge_pad=edge_pad,visible_pixels=visible_pixels,device=gpu,expected_source_sha256=expected_source_sha256)
            if key_rd is not None:receipt['key_rd']=key_rd.finish(frames)
            if profile is not None:
                need(profile['stages']['frame_other']['calls']==frames,'host profile frame count')
                receipt['host_profile']=profile
            if entropy is not None:receipt['native_entropy']=entropy.finish(frames)
            if coeff is not None:receipt['native_coeff']=coeff.finish()
            if cost is not None:receipt['native_cost']=cost.finish()
            if anchor is not None:receipt['native_anchor']=anchor.finish()
            if leaf_reuse:
                v=native.d01_leaf_reuse
                need(v['snapshots']==3*v['leaves']>0 and v['plane_consumers']==3*v['header_reuses'] and v['plane_consumers']==v['snapshots']+v['avoided_extractions'],'leaf reuse accounting')
                receipt['leaf_reuse_stats']=dict(v)
            if motion_dedup:
                v=native.d01_motion_dedup
                need(v['leaves']==native.d01_leaf_reuse['leaves'] and v['leaves']<=v['unique']<=v['requested']<=3*v['leaves'] and v['requested']==v['unique']+v['avoided'] and v['unique']==native.d01_leaf_reuse['header_reuses'],'motion dedup accounting')
                receipt['motion_dedup_stats']=dict(v)
            if leaf_metadata:
                from persistent_handoff import verify_leaf_metadata
                v=native.d01_leaf_metadata;verify_leaf_metadata(v,receipt['leaf_reuse_stats'])
                receipt['leaf_metadata_stats']=dict(v)
        if spool is not None:
            spool.flush();__import__('os').fsync(spool.fileno());spool.close();spool=None
        if gpu is not None:
            d=gpu.close();e=d['frame_epoch']
            need(d['context_destroyed'] and not d['cleanup_errors'] and e['published']==frames and e['last_epoch']==frames-1 and e['active'] is None and e['rolling_inter']==receipt['inter_frames'] and e['rolling_non_last']==receipt['non_last'],'persistent GPU epoch proof')
            if route=='rolling-motion':
                from wide_rolling import verify_motion
                receipt['motion']=verify_motion(d,receipt['inter_frames'],shared_source,compact_prediction)
            if binding is not None:receipt['batch_binding']=binding.finish(d)
            if ordered is not None:receipt['ordered_io']=ordered.finish()
            if resident_score:
                r=d['resident_source'];need(r['uploads']==frames and r['active'] is None and r['retired'] is True and not r['failed'] and r['groups']>0 and r['source_bytes_avoided']>r['upload_bytes'],'persistent resident source proof')
            else:need(d['resident_source'] is None,'unexpected resident source')
            receipt['device']=d
        receipt['cpu_hardware']=native.hardware_report()
        pin_files(assets);sink.context.update(receipt)
        return sink.seal(ffmpeg=str(paths['ffmpeg']),ffprobe=str(paths['ffprobe']),timeout=decode_timeout)
    except BaseException as exc:
        owner.abort()
        if spool is not None:spool.close()
        if sink is not None:sink.abort()
        if gpu is not None and not gpu.closed:gpu.close(exc)
        raise

class ReconSpool:
    """Bounded disk handoff for ordered parent consumption, never a DPB."""
    def __init__(self,sink,spool):self.sink=sink;self.spool=spool
    def append_committed(self,index,packet,recon,key,*,evidence=None):
        self.sink.append_committed(index,packet,recon,key,evidence=evidence)
        need(self.spool.write(recon)==len(recon),'persistent spool write')
        self.sink.ledger.flush();self.sink.stream.flush()
