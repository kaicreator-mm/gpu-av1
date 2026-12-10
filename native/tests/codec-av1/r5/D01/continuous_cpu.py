"""D01 prepared consumer of C02's native closed-GOP CPU/SM70 path.
Only a correctness/continuity witness; no B00 timing or product authority.
"""
import argparse
import json
from pathlib import Path
from hashlib import sha256
import os
import sys
import subprocess
from time import perf_counter_ns
from stream_output import StreamOutput, need, digest_file
from graph_route import GraphRoute
from picture_io import PictureIO
from native_window import NativeWindow
from schedule_portfolio import Knobs, bind_runtime


def run(a):
    need(2 <= a.frames <= 36000 and len(os.sched_getaffinity(0)) == 1, 'bounded CPU scope')
    for directory in ('research/g06i','research/g06f/f02','native/tests/codec-av1/r5/C01',
                      'native/tests/codec-av1/r5/B04','native/modules/codec-av1/algorithms/filter',
                      'native/modules/codec-av1/algorithms/mode','native/modules/codec-av1/physical/rd',
                      'native/modules/codec-av1/semantic/long_gop'):
        sys.path.insert(0,str(a.repo/directory))
    from encode_cli import NativeCPU, build
    from codec_aligned import codec
    from adaptive_partition import encode_frame
    from rolling_refs import RollingReferences, selected_header
    import deblock
    g=(640,384); f=368640; q=208; lr=8
    need(a.input.stat().st_size == a.frames*f, 'source extent')
    levels=deblock.config(32,24,2); cdef=(4,8,2,6,1)
    need(a.route in ('cpu','graph-cpu','graph-sm70'), 'explicit route')
    need((a.filter_cubin is not None) == (a.route == 'graph-sm70'), 'explicit filter cubin route')
    need(a.filter_window == 1 or (a.route == 'graph-sm70' and a.filter_window in (2,4)), 'explicit filter window')
    need(a.region_session_lib is None or a.route in ('graph-cpu','graph-sm70'),'explicit graph session route')
    need(not a.region_cache or a.region_session_lib is not None,'explicit cache library')
    need(not a.rd_reuse or a.route in ('graph-cpu','graph-sm70'),'explicit RD reuse route')
    need((a.resident_window_lib is not None)==(a.resident_window in (2,4)) and
         (a.resident_window==1 or (a.route=='graph-sm70' and a.filter_window==1)),
         'resident window diagnostic scope')
    need(not a.direct_handoff or a.resident_window in (2,4),'direct resident route')
    need(not a.fast_projection or a.route in ('graph-cpu','graph-sm70'),'fast projection graph scope')
    need(not a.prediction_reuse or a.route in ('graph-cpu','graph-sm70'),'prediction reuse graph scope')
    need(not a.gpu_rd_score or (a.route=='graph-sm70' and a.direct_handoff and a.resident_window in (2,4) and a.filter_window==1),'GPU RD score graph scope')
    if a.schedule_manifest is not None:
        need(a.region_cache==(a.region_session_lib is not None),'bound cache flag')
    if a.route in ('graph-cpu','graph-sm70'):
        need(a.assets is not None and a.control is not None, 'explicit graph assets')
        lib=a.build/'native.so'; graph=GraphRoute(a.assets,a.control,filter_cubin=a.filter_cubin,region_session_lib=a.region_session_lib,rd_reuse=a.rd_reuse,
                         resident_window_lib=a.resident_window_lib,resident_window=a.resident_window,direct_handoff=a.direct_handoff,fast_projection=a.fast_projection,prediction_reuse=a.prediction_reuse,gpu_rd_score=a.gpu_rd_score)
    else:
        need(a.assets is None and a.control is None, 'unused graph assets')
        # Bound calibration uses the same prebuilt, manifest-pinned native
        # library as graph routes. Legacy unbound diagnostics retain build().
        if a.schedule_manifest is not None:
            lib=a.build/'native.so'
            need(lib.is_file(),'bound native library absent')
        else:
            lib,_,_=build(a.build,False,False)
        graph=None
    native_sha=digest_file(Path(lib)); source_sha=digest_file(a.input)
    context=dict(route=a.route,source_sha256=source_sha,native_sha256=native_sha,
                 graph_assets=graph.identity if graph else None, qindex=q,geometry=list(g), filter_window=a.filter_window,io_window=a.io_window,native_window=a.native_window,region_cache=a.region_session_lib is not None,rd_reuse=a.rd_reuse,resident_window=a.resident_window,direct_handoff=a.direct_handoff,fast_projection=a.fast_projection,prediction_reuse=a.prediction_reuse,gpu_rd_score=a.gpu_rd_score)
    schedule_args=(a.schedule_manifest,a.candidate_id,a.schedule_assets,a.protocol_sha)
    need(all(x is None for x in schedule_args) or all(x is not None for x in schedule_args),'complete schedule binding')
    if a.schedule_manifest is not None:
        head=subprocess.check_output(['git','-C',str(a.repo),'rev-parse','HEAD'],text=True,timeout=10).strip()
        dirty=subprocess.check_output(['git','-C',str(a.repo),'status','--porcelain','--untracked-files=all'],text=True,timeout=10)
        need(not dirty,'tracked source drift')
        context['schedule']=bind_runtime(json.loads(a.schedule_manifest.read_text()),a.candidate_id,
            head=head,protocol=a.protocol_sha,source=source_sha,frames=a.frames,
            assets=json.loads(a.schedule_assets.read_text()),actual_assets=dict(native=native_sha,graph=context['graph_assets']),
            knobs=Knobs(a.route,a.filter_window,a.io_window,a.native_window,a.region_session_lib is not None,a.rd_reuse,a.fast_projection,
                        a.prediction_reuse,a.resident_window,a.direct_handoff,a.gpu_rd_score))
    seq,_=codec.prior.seq(g,True,True)
    kh,_=codec.prior.header(q,levels,cdef,lr,False)
    chain=RollingReferences(max_gop=12)
    sink=StreamOutput(a.out,width=g[0],height=g[1],fps=30,frames=a.frames,context=context)
    source_read=sha256()
    cpu=NativeWindow(lambda:NativeCPU(lib,g,max_frames=4,qindex=q),frames=a.frames,
                     window=a.native_window,geometry=g,qindex=q)
    try:
        encode_start=perf_counter_ns(); picture_ns=[]
        if a.filter_window>1:
            graph.configure_filter_window(a.frames,a.filter_window,lambda:NativeCPU(lib,g,max_frames=4,qindex=q))
        with a.input.open('rb') as source, PictureIO(source,sink,frames=a.frames,frame_bytes=f,window=a.io_window) as pipe:
            previous=None; raw=pipe.take(); future=pipe.take()
            for i in range(a.frames):
                picture_start=perf_counter_ns()
                plan=chain.begin(i,raw,previous,future or None)
                native=cpu.acquire(i)
                source_read.update(raw)
                if graph:
                    tile,y,l,proof=graph.encode(raw,plan,chain,native,g,cdef=cdef,restoration=lr,encode_frame=encode_frame)
                else:
                    if plan.key:
                        tile,y,l=encode_frame(raw,0,native,g,restoration=lr)
                    else:
                        reference=chain.get(i,plan.generation)
                        tile,y,l=encode_frame(raw,1,native,g,reference=reference,rd_zero=True,restoration=lr)
                    y=native.deblock(y,g,[b['split'] for b in l['blocks']],32,24,2,l.get('tx_splits'),l.get('tx_grid'))
                    pre_cdef=y; y=native.cdef(y,g,l['skip_grid'],cdef)
                    y=native.restoration(y,g,lr,pre_cdef)
                    proof=None
                if plan.key: hdr=kh
                else:
                    need(l['reference_sha256']==sha256(plan.reference).hexdigest(),'selected reference identity')
                    hdr,_=selected_header(plan,q,levels,cdef,lr)
                packet=codec.prior.obu(2,b'')+(seq if i==0 else b'')+hdr+tile
                need(len(y)==f and 0<len(packet)<=12500,'packet and reconstruction extent')
                pipe.drain_output()
                slots=chain.publish_selected(plan,y)
                pipe.append_committed(i,packet,y,plan.key,evidence=dict(generation=chain.generation,
                    selected_slot=plan.selected_slot,selected_index=plan.selected_index,refresh_slot=plan.refresh_slot,
                    reference_sha256=sha256(plan.reference).hexdigest() if plan.reference is not None else None,
                    slots=slots,graph_proof=proof))
                cpu.complete(i,native)
                del native
                previous=raw; raw=future; future=pipe.take() if i+1<a.frames else b''
                picture_ns.append(perf_counter_ns()-picture_start)
            need(not raw and not future and chain.next_index==a.frames,'source/commit extent')
            sink.context['io']=pipe.finish()
            sink.context['native_reuse']=cpu.finish()
        if graph:
            sink.context['region_plan_session']=graph.finish()
            if graph.rd_reuse: sink.context['rd_reuse_report']=graph.rd_reuse.finish()
            if graph.resident_window: sink.context['resident_window_report']=graph.resident_window.finish()
            if graph.prediction_reuse: sink.context['prediction_reuse_report']=graph.prediction_reuse.finish()
        sink.context['encode_timing']=dict(wall_ns=perf_counter_ns()-encode_start,picture_ns=picture_ns,
            scope='source ingress through committed output drain; excludes build and verification')
        need(source_read.hexdigest()==source_sha and digest_file(Path(lib))==native_sha,'input/native drift')
        if graph: graph.check_identity()
        return sink.seal(timeout=a.timeout)
    except BaseException:
        cpu.abort(); chain.abort(); sink.abort()
        if graph: graph.abort()
        raise


if __name__=='__main__':
    p=argparse.ArgumentParser()
    for n in ('repo','input','out','build'): p.add_argument('--'+n,type=Path,required=True)
    p.add_argument('--frames',type=int,required=True)
    p.add_argument('--route',choices=('cpu','graph-cpu','graph-sm70'),default='cpu')
    p.add_argument('--assets',type=Path); p.add_argument('--control',type=Path)
    p.add_argument('--filter-cubin',type=Path)
    p.add_argument('--region-session-lib',type=Path)
    p.add_argument('--region-cache',action='store_true')
    p.add_argument('--rd-reuse',action='store_true')
    p.add_argument('--fast-projection',action='store_true')
    p.add_argument('--prediction-reuse',action='store_true')
    p.add_argument('--gpu-rd-score',action='store_true')
    p.add_argument('--direct-handoff',action='store_true')
    p.add_argument('--resident-window-lib',type=Path)
    p.add_argument('--resident-window',type=int,choices=(1,2,4),default=1)
    p.add_argument('--filter-window',type=int,choices=(1,2,4),default=1)
    p.add_argument('--io-window',type=int,choices=(1,2),default=1)
    p.add_argument('--native-window',type=int,choices=(1,2,4),default=1)
    p.add_argument('--schedule-manifest',type=Path); p.add_argument('--candidate-id')
    p.add_argument('--schedule-assets',type=Path); p.add_argument('--protocol-sha')
    p.add_argument('--timeout',type=int,default=3600)
    print(json.dumps(run(p.parse_args())))
