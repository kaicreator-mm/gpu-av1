"""Explicit single-GOP expanded diagnostic CLI provider, owner-service only.

No general planner admission: the existing owner service owns leases, resource
monitor and external publication. The provider owns the one codec/GPU epoch.
"""
from pathlib import Path
from hashlib import sha256
from types import SimpleNamespace
from unittest.mock import patch
from schedule_portfolio import need,digest
from stream_output import digest_file
from wide_pair import pin_files
from wide_reference import INTERNAL,VISIBLE,wide_owner,FRAME as PADDED_FRAME
from wide_gop import FRAME,WIDTH,HEIGHT,FPS
from expanded_gop_witness import FULL_SOURCE,PREFIX_SOURCE,PREFIX_LEDGER,load_prefix,WitnessOutput

SCHEMA='gpu-av1.d01.cli.expanded32.v1'
FIELDS={'schema','source','source_sha256','normalized_sha256','source_mode','provenance','frames','gop','qindex','assets','entropy_pin','expanded'}
PINS={
    'projection':'104891ebc87131838f603bcc8f4f217284f212f157e48a3d90c59af3194725bd',
    'coeff':'af3f8a1c64b6047166cc3fba5a245443f3eac55558ef6c8b6e3c21bb159ed04d',
    'anchor':'7624e3903964f421a5566ffaa662ff4384f7be76d659d61a1716d03f6290d174',
    'cubin':'19b83a31c7b85c25f471d341e278484dfb0c4372cd6c6f81ec810ffbd6929c0d',
    'spec':'9d9a54994541adbd61e83f9af95aad818ea8e5608d090a9553d2178bbef52998',
    'prefix':PREFIX_LEDGER,
}
NATIVE_PINS={
    'validator':'f146600081d78692d3e7b827889a463dc57aad1bd39547ece0a2afa2396b6eec',
    'cost_bridge':'46a169b19df247bdb2f074fc35d5e508a2d735b579691b87fcb5fd97ce2f152e',
}
def selected_pins(expanded):
    need(type(expanded) is dict and set(expanded) in (set(PINS),set(PINS)|set(NATIVE_PINS)),'expanded CLI exact provider roles')
    return dict(PINS,**NATIVE_PINS) if 'validator' in expanded else PINS

ENTROPY='3526580b6957f1dbef18125b354c420576eb2e03b2c4d9d7b993c31b129792cf'

def validate(c):
    need(type(c) is dict and set(c)==FIELDS and c['schema']==SCHEMA,'expanded CLI schema')
    need(c['frames'] in (8,120) and type(c['frames']) is int and type(c['gop']) is int and c['gop']==120 and type(c['qindex']) is int and c['qindex']==8,'expanded CLI fixed GOP/Q')
    need(c['source_mode']=='raw' and c['provenance']=='owner_supplied_nonholdout' and c['source_sha256']==c['normalized_sha256']==(FULL_SOURCE if c['frames']==120 else PREFIX_SOURCE),'expanded CLI source scope')
    need(type(c['source']) is str and Path(c['source']).is_absolute(),'expanded CLI source path')
    e=c['expanded'];pins=selected_pins(e)
    for k,expected in (*pins.items(),('entropy_pin',ENTROPY)):
        p=c[k] if k=='entropy_pin' else e[k]
        need(type(p) is dict and set(p)=={'path','sha256'} and p['sha256']==expected and type(p['path']) is str and Path(p['path']).is_absolute(),'expanded CLI provider identity '+k)
    return c

def preflight(c):
    from wide_pipeline import check_pin,validate_plan
    validate(c);paths=pin_files(c['assets']);n=c['frames'];expected=c['source_sha256']
    src=Path(c['source']);need(src.resolve()==src and src.is_file() and src.stat().st_size==n*FRAME and digest_file(src)==expected,'expanded CLI source pin')
    with src.open('rb') as f:need(sha256(f.read(8*FRAME)).hexdigest()==PREFIX_SOURCE,'expanded CLI source prefix')
    check_pin(c['entropy_pin'])
    for p in c['expanded'].values():check_pin(p)
    spec=Path(c['expanded']['spec']['path']);need(spec.name=='10.additional.tables.md','expanded normative table path')
    from expanded_score import scan_tables
    scan_tables(spec.parent);load_prefix(c['expanded']['prefix']['path'])
    plan=dict(lanes=[dict(cpu=0,route='rolling-motion')],placements=[0])
    validate_plan(plan,n,{0},gop=120)
    lineage=dict(source_sha256=expected,normalized_sha256=expected,provenance=c['provenance'],source_mode='raw',frames=n)
    strategy=dict(graph_pins=None,filter_pin=None,gpu_filters=False,expanded=c['expanded'],rd_scale=128)
    return src,lineage,plan,strategy

def verify_compute(x,n,expected,*,scene_window=None,native_dc36=False,split_key155=False,split_capacity4=False):
    # Both the historical short witness and new CLI must satisfy the same
    # physical evidence contract; no synthesized CLI metadata for replay.
    g=x['gpu'];m=g['resident_motion'];motion=m['motion'];frac=motion['fractional'];epoch=m['epoch']
    p=x['projection'];f=p['fused_anchor'];cost=x['expanded_cost'];leaf=x['expanded_leaf'];e=x['native_entropy']
    if scene_window is not None:
        need(type(split_key155) is bool,'explicit split scope')
        need(type(split_capacity4) is bool and (not split_capacity4 or split_key155),'explicit capacity scope')
        if split_capacity4:
            from scene_capacity4_windows import window
        elif split_key155:
            from scene_split_windows import window
        else:
            from scene_fast_windows import window
        need(scene_window==window(scene_window['ordinal']) and n==scene_window['frames'] and expected==scene_window['segment_sha256'] and x['scene_window']==scene_window,'expanded scene compute binding')
    need(type(n) is int and (n in (8,120) if scene_window is None else 3<=n<=120) and x['frames']==n and x['source_sha256']==expected and x['qindex']==8 and x['rd_scale']==128 and x['inter_frames']==n-1 and x['formal_authority'] is False and x['context_destroyed'] is True,'expanded compute identity')
    need(type(x['wall_ns']) is int and x['wall_ns']>0 and 0<=x['non_last']<=n-1 and 0<x['peak_cpb_bits']<=12000000 and 0<x['peak_decoder_pool']<=10,'expanded compute timing')
    need(g['frames']==n and g['source_upload_bytes']==n*PADDED_FRAME and 0<g['expanded_candidates']<=g['candidates']<=18*g['waves'] and g['groups']>g['waves'] and g['launches_saved']==g['groups']-g['waves'] and 3<g['peak_groups']<=9 and 0<g['peak_ac']<=18,'expanded CLI wave proof')
    need(motion['frames']==frac['frames']==n-1 and epoch['published']==n and epoch['last_epoch']==n-1 and epoch['active'] is None and epoch['rolling_inter']==n-1 and epoch['rolling_non_last']==x['non_last'] and motion['active'] is False,'expanded CLI motion proof')
    need(motion['shared_source'] is True and frac['compact_prediction'] is True and motion['shared_source_frames']==n-1 and motion['upload_bytes']==motion['shared_source_bytes_avoided']==(n-1)*PADDED_FRAME and motion['searches']==frac['searches']>0 and m['launches']==motion['launches']+frac['launches']>0,'expanded motion residency proof')
    need(type(native_dc36) is bool,'native DC36 explicit scope')
    anchor_pin=PINS['anchor']
    if native_dc36:
        from expanded_scene import CUT8
        anchor_pin='4ba2a80c374c2ad54c9beaef4b8a2c9f846d2028b91296d94426e596c78857df'
        short=scene_window is None and n==8 and expected==CUT8
        long=scene_window is not None and ((not split_key155 and scene_window['ordinal']==2 and n==117) or (split_key155 and (scene_window['ordinal'],n) in ((2,32),(3,85))))
        need((short or long) and x['native_dc36'] is True and x['anchor_dc36_sha256']==anchor_pin,'native DC36 witness scope')
        need(f['formal_authority'] is False and 0<f['dc36_skipped']<=f['inter_anchors'] and f['projected_inter']+f['dc36_skipped']==f['inter_anchors'] and f['avoided_ac_projections']==31*f['dc36_skipped'],'native DC36 actual projection proof')
        dc=x['dc_search']
        need(len(dc)==n-1 and sum(z['calls'] for z in dc)==f['inter_anchors'] and sum(z['eligible'] for z in dc)==f['dc36_skipped'] and sum(z['removed_tickets'] for z in dc)==0,'native DC36 post-gate accounting')
    need(p['prefix']==32 and p['ac_cap']==255 and p['library_sha256']==PINS['projection'] and f['library_sha256']==anchor_pin and p['projections']==p['key_anchors']+p['inter_anchors']==f['calls']>0 and p['key_anchors']==f['key_anchors']>0 and p['inter_anchors']==f['inter_anchors']>0 and p['saturation']==f['saturation'],'expanded CLI anchor proof')
    need(cost['library_sha256']==PINS['coeff'] and 0<cost['expanded_calls']<=cost['cost_calls']==cost['compact_rate_calls'] and 0<cost['expanded_symbols']<=cost['cost_symbols'],'expanded CLI cost proof')
    from expanded_leaf import verify_leaf
    need(leaf==verify_leaf(leaf['leaf_reuse'],leaf['metadata']) and leaf['leaf_reuse']['plane_consumers']==p['projections'],'expanded CLI leaf proof')
    need(e['library_sha256']==ENTROPY and e['frames']==n and e['symbols']>0 and e['payload_bytes']>0,'expanded CLI entropy proof')

def verify_native(x,expanded):
    pins=selected_pins(expanded);p=x['projection'];cost=x['expanded_cost']
    if 'validator' in pins:
        need(p.get('validator_sha256')==pins['validator'] and cost.get('bridge_sha256')==pins['cost_bridge'] and cost.get('bridge_profiles')==cost['profiles']>0,'expanded native provider proof')
    else:
        need('validator_sha256' not in p and 'bridge_sha256' not in cost and 'bridge_profiles' not in cost,'unexpected expanded native provider proof')

def verify_receipt(r,c,plan):
    x=r['context'];n=c['frames']
    need(r['frames']==n and r['keys']==[0] and r['dual_decoder_exact'] is True and r['product_qualified'] is False,'expanded CLI completed stream')
    need(x['cli_manifest_id']==digest(c) and x['plan_id']==digest(plan) and x['expanded']==c['expanded'] and x['entropy_pin']==c['entropy_pin'] and x['gop']==120 and x['cubin_sha256']==PINS['cubin'],'expanded CLI identity')
    need(x['exact_prefix_frames']==8 and x['prefix_ledger_sha256']==PREFIX_LEDGER,'expanded CLI prefix proof')
    verify_compute(x,n,c['source_sha256']);verify_native(x,c['expanded'])

def verify_segment_receipt(r,c,plan,segment):
    from expanded_source import verify_segment
    verify_segment(segment)
    x=r['context'];n=120;expected=segment['segment_sha256']
    need(r['frames']==n and r['keys']==[0] and r['dual_decoder_exact'] is True and r['product_qualified'] is False,'expanded distinct completed stream')
    need(x['cli_manifest_id']==digest(c) and x['plan_id']==digest(plan) and x['expanded']==c['expanded'] and x['entropy_pin']==c['entropy_pin'] and x['gop']==120 and x['cubin_sha256']==PINS['cubin'] and x['segment']==segment and x['input_lineage']['segment']==segment,'expanded distinct receipt identity')
    first=segment['gop']==0
    need(x['exact_prefix_frames']==(8 if first else 0) and x['prefix_ledger_sha256']==(PREFIX_LEDGER if first else None),'expanded distinct prefix proof')
    verify_compute(x,n,expected);verify_native(x,c['expanded'])

def run(c,out,*,context,authorize):
    need(callable(authorize) and authorize(digest(c)) is True,'expanded external admission')
    return run_lane(c,out,context=context,lane_cpu=0,parallel=False)

def run_lane(c,out,*,context,lane_cpu,parallel,segment=None):
    import os
    need(type(parallel) is bool and type(lane_cpu) is int and lane_cpu in (0,1,2) and (parallel or lane_cpu==0) and (segment is not None or lane_cpu in (0,1)),'expanded lane scope')
    src,lineage,plan,strategy=preflight(c);n=c['frames'];expected=c['source_sha256']
    if parallel:
        need(n==120 and 'validator' in c['expanded'],'expanded parallel lane scope')
        if segment is None:
            need(os.environ.get('R5_D01_EXPANDED_DUAL')==digest(c),'expanded dual binding')
        else:
            from expanded_source import verify_segment,binding,open_slice
            from expanded_multigop import PLAN
            verify_segment(segment)
            need(PLAN['placements'][segment['gop']]==lane_cpu and os.environ.get('R5_D01_EXPANDED_DISTINCT')==binding(c,PLAN),'expanded distinct lane binding')
            src=Path(segment['source']);expected=segment['segment_sha256']
            lineage=dict(source_sha256=expected,normalized_sha256=expected,provenance=c['provenance'],source_mode='raw',frames=n,segment=segment)
        plan['lanes'][0]['cpu']=lane_cpu
    else:need(segment is None,'expanded single source scope')
    need(context['cli_manifest_id']==digest(c),'expanded manifest context')
    from panel_host import cgroup,check_limits,stable_limits,gpu_idle
    before=cgroup();check_limits(before,cpus=(lane_cpu,))
    need(os.environ.get('OMP_NUM_THREADS')=='1' and not any(v!='0' for k,v in os.environ.items() if k.startswith('GPU_AV1_EXPERIMENTAL_')),'expanded environment')
    # Caller holds the existing service lease; no nested lease.
    if not parallel:gpu_idle()
    import encode_cli
    from encode_cli import NativeCPU
    from codec_aligned import edge_pad,visible_pixels,codec
    from rolling_refs import selected_header
    from wide_quantizer import adapter,private_module
    from wide_persistent import encode_stream,PACKET_CAP
    from expanded_residual import expanded_scope
    from expanded_wave import wave_scope
    from expanded_motion import Motion
    from expanded_leaf import leaf_scope
    from expanded_coeff import expanded_cost_scope
    from persistent_entropy import entropy_scope
    paths=pin_files(c['assets']);p={k:Path(v['path']) for k,v in c['expanded'].items()};spec=p['spec'].parent
    here=Path(__file__).resolve().parent
    loc=next((d/'research/g06f/f01/adaptive_partition.py' for d in (here,*here.parents) if (d/'research/g06f/f01/adaptive_partition.py').is_file()),None)
    need(loc is not None,'expanded selected partition unavailable')
    ap=private_module(SimpleNamespace(__file__=str(loc)),'expanded_cli_partition')
    Native,prior,header,encoder=adapter(8,NativeCPU,codec.prior,selected_header,ap.encode_frame)
    with patch.dict(os.environ,{'GPU_AV1_CPU_PROJECTION':'avx2'}):
        native=Native(paths['native'],INTERNAL,max_frames=4,qindex=8,lane_cpu=lane_cpu)
    native.max_frames=n;native.rd_lambda*=128
    owner=wide_owner(120,fixed=True)
    ctx=dict(context,scope=SCHEMA,route='expanded32-resident-motion',qindex=8,gop=120,rd_scale=128,expanded=c['expanded'],entropy_pin=c['entropy_pin'],plan=plan,plan_id=digest(plan),input_lineage=lineage,cubin_sha256=PINS['cubin'],formal_authority=False)
    prefix=load_prefix(p['prefix']) if segment is None or segment['gop']==0 else ()
    if segment is not None:ctx['segment']=segment
    sink=WitnessOutput(out,prefix=prefix,width=WIDTH,height=HEIGHT,fps=FPS,frames=n,packet_cap=PACKET_CAP,context=ctx,distinct=segment is not None)
    try:
        with expanded_scope(native,encoder,spec,p['projection'],32,255,inter=True,anchor_lib=p['anchor'],validate_lib=p.get('validator')) as proj,entropy_scope(c['entropy_pin'],encoder) as entropy:
            with wave_scope(p['cubin'],spec,encoder.__globals__['ac'].validate_coeff) as wave,expanded_cost_scope(p['coeff'],encoder,spec,bridge=p.get('cost_bridge')) as cost:
                motion=Motion(wave,native,owner,n)
                with patch.multiple(native,create=True,frontier_enabled=True,motion_trials=True,submit_score_wave=wave.submit,consume_score_wave=wave.consume,partition_motion_gpu=motion.motion,partition_search=motion.search,refine_partition_gpu=motion.refine),leaf_scope(native,True) as leaf:
                    def selected(raw,index,provider,*a,**kw):return wave.encode(encoder,raw,index,provider,*a,**kw)
                    with (open_slice(segment) if segment is not None else src.open('rb')) as f:
                        receipt=encode_stream(f,sink,frames=n,native=native,owner=owner,prior=prior,selected_header=header,encode_frame=selected,edge_pad=edge_pad,visible_pixels=visible_pixels,device=motion,expected_source_sha256=expected)
                receipt['expanded_leaf']=leaf;receipt['expanded_cost']=cost.finish();stats=wave.finish(n)
            ce=entropy.finish(n)
        if not parallel:gpu_idle()
        preflight(c);stable_limits(before,cgroup(),cpus=(lane_cpu,))
        sink.context.update(receipt,projection=proj,gpu=stats,native_entropy=ce,context_destroyed=True)
        verify_compute(sink.context,n,expected);verify_native(sink.context,c['expanded'])
        r=sink.seal(ffmpeg=str(paths['ffmpeg']),ffprobe=str(paths['ffprobe']),timeout=60)
        if segment is None:verify_receipt(r,c,plan)
        else:verify_segment_receipt(r,c,plan,segment)
        return r
    except BaseException:
        sink.abort();owner.abort();raise
