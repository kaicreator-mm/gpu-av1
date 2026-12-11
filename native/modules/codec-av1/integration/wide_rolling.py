"""Native wide rolling-reference candidate. Existing edge and entropy code.
Bounded 2..4-picture groups; explicit compact/frontier and regional graph routes. Optional explicit native visible deblock/CDEF. No restoration.
"""
import hashlib
import struct
from time import perf_counter_ns
from schedule_portfolio import need
from wide_reference import wide_owner,INTERNAL,VISIBLE
from wide_gop import FRAME,WIDTH,HEIGHT,FPS
from wide_quantizer import supported, check_scope


def encode_group(raw,n,native,*,owner,edge_pad,visible_pixels,prior,selected_header,encode_frame,timing,device=None,filters=None):
    need(type(n) is int and 2<=n<=4 and type(raw) is bytes and len(raw)==n*FRAME,'wide rolling extent')
    need(native.geometry==INTERNAL and supported(native.qindex) and native.max_frames>=n,'wide native profile')
    need(owner.next_index==0 and owner.max_gop==n,'fresh rolling owner')
    levels=(0,0,0,0,0) if filters is None else filters.levels
    cdef=None if filters is None else filters.cdef
    seq,_=prior.seq(VISIBLE,cdef is not None,False)
    kh,_=prior.header(native.qindex,levels,cdef,None,False)
    packets=[];recon=[];rows=[];related=[];keys=[];previous=None
    try:
        start=perf_counter_ns()
        for i in range(n):
            src=edge_pad(raw[i*FRAME:(i+1)*FRAME],VISIBLE)
            future=edge_pad(raw[(i+1)*FRAME:(i+2)*FRAME],VISIBLE) if i+1<n else None
            plan=owner.begin(i,src,previous,future)
            if device is not None:device.begin_frame(i,plan.key,plan.reference)
            if plan.key:
                tile,padded,l=encode_frame(src,i,native,INTERNAL,visible_height=1080);header=kh
            else:
                ref=owner.get(i,plan.generation)
                tile,padded,l=encode_frame(src,i,native,INTERNAL,reference=ref,rd_zero=True,partition_motion=True,radius=16,half=True,visible_height=1080)
                header,_=selected_header(plan,native.qindex,levels,cdef,None)
            shown=visible_pixels(padded)
            if filters is not None:
                shown,proof=filters.apply(shown,l)
                l['wide_filter']=proof
            published=edge_pad(shown,VISIBLE)
            if filters is not None:
                proof.update(visible_sha256=hashlib.sha256(shown).hexdigest(),published_sha256=hashlib.sha256(published).hexdigest())
            packet=prior.obu(2,b'')+(seq if i==0 else b'')+header+tile
            packets.append(packet);related.append(len(header)+len(tile));keys.append(plan.key)
            level=timing(VISIBLE,packets,related,keys)
            if device is not None:device.publish_frame(i,published)
            slots=owner.publish_selected(plan,published)
            l['tile'].pop('symbols')
            rows.append(dict(l,index=i,key=plan.key,slots=slots,generation=owner.generation,recon_sha256=hashlib.sha256(published).hexdigest(),
                rolling=dict(selected_slot=plan.selected_slot,selected_index=plan.selected_index,refresh_slot=plan.refresh_slot,reason=plan.reason,scores=plan.scores,
                             reference_sha256=hashlib.sha256(plan.reference).hexdigest() if plan.reference is not None else None)))
            previous=src;recon.append(shown)
        # Re-evaluate inherited timing's decoder pool using actual slot lineage.
        from fractions import Fraction
        peak=0;slots=[None]*8
        for i,(t,row) in enumerate(zip(level['frames'],rows,strict=True)):
            active={v for v in slots if v is not None}
            active.update(v['index'] for v in level['frames'][:i] if Fraction(v['presentation'])>=Fraction(t['removal']))
            peak=max(peak,len(active)+1);need(peak<=10,'wide rolling decoder pool')
            slots=row['slots'];t['slots']=slots
        level['peak_pool']=peak
        ivf=struct.pack('<4sHH4sHHIIII',b'DKIF',0,32,b'AV01',WIDTH,HEIGHT,FPS,1,n,0)
        ivf+=b''.join(struct.pack('<IQ',len(p),i)+p for i,p in enumerate(packets))
        return ivf,b''.join(recon),dict(frames=rows,level=level),dict(device=None,wall_ms=(perf_counter_ns()-start)/1e6,scope='wide rolling compact GPU score' if device is not None else 'wide rolling CPU only')
    except BaseException:
        owner.abort();raise


def native_rolling_encoder(native_lib,cubin=None,*,frontier=False,graph_pins=None,filter_pin=None,gpu_filters=False,lane_cpu=None,motion=False,qindex=208):
    check_scope(qindex,frontier=frontier,graph_pins=graph_pins,filter_pin=filter_pin,gpu_filters=gpu_filters)
    need(type(motion) is bool and (not motion or cubin is not None and not frontier and graph_pins is None and filter_pin is None),'explicit wide motion route')
    need(type(gpu_filters) is bool and (not gpu_filters or cubin is not None and filter_pin is not None and not frontier),'explicit visible GPU filter route')
    need(type(frontier) is bool and (not frontier or cubin is not None) and not (frontier and graph_pins is not None),'wide frontier route')
    need(graph_pins is None or 'resident' not in graph_pins or cubin is not None,'wide resident GPU scope')
    from encode_cli import NativeCPU
    from codec_aligned import edge_pad,visible_pixels,codec,timing
    from rolling_refs import selected_header
    from adaptive_partition import encode_frame
    from wide_quantizer import adapter
    NativeCPU,prior,selected_header,encode_frame=adapter(qindex,NativeCPU,codec.prior,selected_header,encode_frame)
    def encode(raw,n):
        native=NativeCPU(native_lib,INTERNAL,max_frames=4,qindex=qindex,**({} if lane_cpu is None else dict(lane_cpu=lane_cpu)));owner=wide_owner(n);gpu=None;binding=None;graph=None
        if cubin is not None:
            import os
            from adaptive_gpu import AdaptiveGPU
            from resource_contract import FrameEpoch
            from wide_epoch import rolling_epoch_type
            need(os.environ.get('GPU_AV1_EXPERIMENTAL_FRONTIER','0')==str(int(frontier)) and not any(v!='0' for k,v in os.environ.items() if k.startswith('GPU_AV1_EXPERIMENTAL_') and k!='GPU_AV1_EXPERIMENTAL_FRONTIER'),'wide rolling provider scope')
            if gpu_filters:
                from wide_gpu_filters import construct
                gpu=construct(cubin,native,AdaptiveGPU,edge_pad)
            else:gpu=AdaptiveGPU(cubin,native,**({"wide_motion":True} if motion else {}))
        try:
            filters=None
            if filter_pin is not None:
                from wide_filters import VisibleFilters,verify_filter_frames
                filters=VisibleFilters(filter_pin)
                if gpu_filters:
                    from wide_gpu_filters import VisibleGPUFilters
                    filters=VisibleGPUFilters(gpu)
            if gpu is not None:
                need(gpu.source_frame is None and (gpu.filters is not None)==gpu_filters and (gpu.partition_motion_gpu is not None)==motion and gpu.frontier_enabled is frontier and not gpu.child_waves_enabled,'wide rolling device scope')
                gpu.epoch=rolling_epoch_type(FrameEpoch)(owner,n)
                if frontier:
                    from wide_frontier_binding import RollingWaveBinding
                    binding=RollingWaveBinding(gpu,owner)
                    gpu.submit_score_wave=binding.submit;gpu.consume_score_wave=binding.consume
            frame_encoder=encode_frame
            if graph_pins is not None:
                from wide_region_graph import WideGraph,verify_graph_frames
                graph=WideGraph(graph_pins);frame_encoder=graph.encode
            ivf,recon,ledger,metrics=encode_group(raw,n,gpu if gpu is not None else native,owner=owner,edge_pad=edge_pad,
                visible_pixels=visible_pixels,prior=prior,selected_header=selected_header,encode_frame=frame_encoder,timing=timing,device=gpu,filters=filters)
            if filters is not None:
                filters.check_identity();metrics['wide_filter']=verify_filter_frames(ledger['frames'])
            if graph is not None:
                metrics['wide_resident']=graph.finish();metrics['scope']='wide rolling B05 regional graph'
                metrics['wide_graph']=verify_graph_frames(ledger['frames'])
                if metrics['wide_resident'] is not None:
                    need(metrics['wide_resident']['frames']==metrics['wide_graph']['inter_frames'],'wide resident GOP coverage')
            if gpu is not None:
                receipt=gpu.close();e=receipt['frame_epoch'];inter=[r for r in ledger['frames'] if not r['key']]
                need(e['published']==n and e['last_epoch']==n-1 and e['active'] is None and (frontier or e['admitted_frontier_groups']==0) and
                     e['rolling_inter']==len(inter) and e['rolling_non_last']==sum(r['rolling']['selected_index']!=r['index']-1 for r in inter),'wide rolling GPU epoch receipt')
                if binding is not None:metrics['frontier_binding']=binding.finish(receipt)
                if gpu_filters:
                    from wide_gpu_filters import verify_device
                    metrics['wide_gpu_filter']=verify_device(receipt,n)
                if motion:metrics['wide_motion']=verify_motion(receipt,len(inter))
                metrics['device']=receipt
            metrics['quantizer']=dict(qindex=qindex,coeff_context=__import__('wide_quantizer').context(qindex))
            return ivf,recon,ledger,metrics
        except BaseException as exc:
            owner.abort()
            try:
                if graph is not None:graph.abort()
            finally:
                if gpu is not None and not gpu.closed:gpu.close(exc)
            raise
    return encode,lambda shown:edge_pad(shown,VISIBLE)


def verify_motion(receipt,inter,shared=False,compact=False):
    m=receipt['partition_motion_gpu'];f=m['fractional']
    # 30x17 roots, four 32x32 children per root; padded bottom row
    # is excluded from syntax consumption, and fractional output.
    computed=2550*inter;used=2400*inter
    need(m['frames']==f['frames']==inter and m['computed_blocks']==computed and
         m['searches']==f['searches']==f['computed_blocks']==used and
         m['launches']==10*inter and f['launches']==5*inter and m['active'] is False,
         'wide batched motion coverage')
    frame=INTERNAL[0]*INTERNAL[1]*3//2
    need(type(shared) is bool and m.get('shared_source',False)==shared,'motion source identity')
    if shared:
        r=receipt['resident_source'];need(r['uploads']==inter+1 and r['capacity']==frame and m['shared_source_frames']==inter and m['shared_source_bytes_avoided']==frame*inter,'shared motion source proof')
    need(type(compact) is bool and f.get('compact_prediction',False)==compact,'motion compact identity')
    if compact:
        need(shared and f['capacity']==480*12288 and f['metadata_bytes']==computed*28+4*inter and
             0<=f['packed_regions']<=used and 1536*f['packed_regions']<=f['prediction_bytes']<=6144*f['packed_regions'] and
             f['prediction_bytes']<=f['capacity']*inter and f['download_bytes']==f['metadata_bytes']+f['prediction_bytes'],'compact prediction transfer proof')
    else:need(f['download_bytes']==computed*(24+6144),'wide fractional transfer proof')
    need(m['upload_bytes']==(1 if shared else 2)*frame*inter and m['download_bytes']==computed*12,'wide motion transfer proof')
    return dict(inter_frames=inter,computed_regions=computed,consumed_regions=used,
                integer_launches=m['launches'],fractional_launches=f['launches'],
                motion_upload_bytes=m['upload_bytes'],motion_download_bytes=m['download_bytes']+f['download_bytes'])
