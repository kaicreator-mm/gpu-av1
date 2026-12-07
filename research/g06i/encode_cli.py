#!/usr/bin/env python3
"""Runnable bounded YUV420 -> IVF encoder, CPU or resident V100 search."""
import argparse,hashlib,json,os,signal,sys,time
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"g06f"/"f03"))
import run_session as guard
sys.path.insert(0,str(HERE.parent/"g06h"/"h01"))
from resident_motion import ResidentMotion
from codec_aligned import encode,NativeCPU,MotionEncoder,PROFILES
def sha(b):return hashlib.sha256(b).hexdigest()
def need(ok,msg):
    if not ok:raise RuntimeError(msg)
def bounded_gpu():
    scope=guard.require_memory_scope()
    guard.DEADLINE=time.monotonic()+115
    signal.signal(signal.SIGALRM,guard.alarm_expired)
    signal.setitimer(signal.ITIMER_REAL,115)
    return scope
def cuda_source(batch=False):
    r=HERE.parent
    source=b"\n".join(((r/"g06h/h01/search.cu").read_bytes(),(r/"g06h/h01/motion_warp.h").read_bytes(),(HERE/"batch/partition_search.cu").read_bytes()))
    if batch:source=b"\n".join(((r/"g06e/inverse.cu").read_bytes(),source,(r/"g06g/native/subpel_math.h").read_bytes(),(HERE/"batch/fractional.cu").read_bytes(),(HERE/"batch/fractional_small.h").read_bytes(),(HERE/"batch/partition_fractional.cu").read_bytes(),(HERE/"batch/residual.cu").read_bytes(),(HERE/"batch/adaptive_score.cu").read_bytes(),(HERE/"batch/sparse_score.h").read_bytes(),(r/"g06g/native/deblock.h").read_bytes().replace(b"#pragma once",b""),(r/"g06g/native/cdef.h").read_bytes().replace(b"#pragma once",b""),(HERE/"batch/filter_math.h").read_bytes()))
    return source
def build(d,gpu=False,batch=False):
    r=HERE.parent;d.mkdir(parents=True,exist_ok=False)
    native=d/"native.so";motion=d/"motion.so"
    guard.run(["g++","-x","c++","-std=c++17","-O3","-fPIC","-shared","-fopenmp",str(r/"g06e/inverse.cu"),str(r/"g06g/native/analysis.cpp"),"-o",str(native)],timeout=35)
    guard.run(["g++","-std=c++17","-O3","-Wall","-Wextra","-Werror","-fPIC","-shared",str(r/"g06h/h01/top2.cpp"),"-o",str(motion)],timeout=25)
    source=cuda_source(batch)
    cubin=guard.compile_kernel(source) if gpu else None
    if cubin is not None:(d/"search.cubin").write_bytes(cubin)
    return native,motion,cubin
def execute(raw,keys,native,motion_lib,cubin=None,fast=True,compact=True,batch=False,visible_geometry=None,radius=16,rd_zero=False,directional=False,half=False,adaptive=False,adaptive_inter=False,deblock_level=0,deblock_chroma=0,deblock_sharpness=0,partition_motion=False,tx_select=False,cdef_params=None,restoration=None,intra_tx=False,gpu_adaptive=False):
    need(not gpu_adaptive or (cubin is not None and adaptive and adaptive_inter and not batch),"adaptive GPU requires GPU and adaptive key/inter; excludes fixed batch")
    need(not batch or cubin is not None,"GPU residual requires compiled GPU backend")
    need(not adaptive or not directional,"adaptive key partition requires DC intra; native edge TX not admitted")
    need(not adaptive_inter or ((cubin is None or gpu_adaptive) and (not half or partition_motion) and (visible_geometry!=(1920,1080) or ((cubin is None or gpu_adaptive) and not deblock_level))),"adaptive inter requires aligned adaptive backend")
    need(not partition_motion or adaptive_inter,"partition motion requires adaptive inter")
    need(not intra_tx or adaptive,"intra TX requires adaptive key")
    need(not tx_select or adaptive_inter,"TX select requires adaptive inter")
    need(tx_select in (False,True,2),"TX select profile")
    from cdef import mode as cdef_config
    cdef_params=cdef_config(cdef_params)
    need(cdef_params is None or (adaptive and adaptive_inter and (cubin is None or gpu_adaptive)),"CDEF requires aligned adaptive key/inter")
    from restoration_wire import config as lr_config
    restoration=lr_config(restoration)
    need(restoration is None or (adaptive and adaptive_inter and (cubin is None or gpu_adaptive)),"Wiener requires aligned adaptive key/inter")
    from deblock import config
    config(deblock_level,deblock_chroma,deblock_sharpness)
    t=time.perf_counter();session=None;cpu_scheduler=None;operation_runtime=None
    import os
    filter_flag=os.environ.get("GPU_AV1_EXPERIMENTAL_LOOP_FILTERS","0")
    need(filter_flag in ("0","1") and (filter_flag=="0" or gpu_adaptive),"loop filters require adaptive CUDA")
    chain_flag=os.environ.get("GPU_AV1_EXPERIMENTAL_FILTER_CHAIN","0")
    need(chain_flag in ("0","1") and (chain_flag=="0" or filter_flag=="1"),"filter chain requires GPU filters")
    schedule=os.environ.get("GPU_AV1_EXPERIMENTAL_CPU_SCHEDULER","0")
    need(schedule in ("0","1"),"CPU scheduler flag")
    need(schedule=="0" or (cubin is None and adaptive and adaptive_inter),"CPU scheduler requires adaptive CPU")

    workers=os.environ.get("GPU_AV1_CPU_WORKERS","1")
    need(workers in ("1","2","3") and (workers=="1" or schedule=="1"),"CPU workers require scheduled CPU")
    previous_affinity=os.sched_getaffinity(0)
    if workers!="1":need(0 in previous_affinity and set(native.hw_profile.affinity)<=previous_affinity,"worker admission affinity changed")
    hw_report=getattr(native,"hardware_report",None)
    hw_enabled=getattr(native,"hw_mode","reference")!="reference" or getattr(native,"hw_measure",False) or os.environ.get("GPU_AV1_CPU_PROJECTION","reference")!="reference"
    hw_before=hw_report() if hw_enabled else None
    reuse_flag=os.environ.get("GPU_AV1_TX_NUMERIC_REUSE","0")
    need(reuse_flag in ("0","1") and (reuse_flag=="0" or (tx_select==2 and adaptive_inter and schedule=="0" and os.environ.get("GPU_AV1_EXPERIMENTAL_CODEC_OPERATIONS","0")=="0")),"TX numeric reuse requires direct inter TX16 tree")
    reuse_stats=dict(portfolios=0,requests=0,hits=0,misses=0,ac_avoided=0,ac_computed=0,peak_entries=0) if reuse_flag=="1" else None
    prune_flag=os.environ.get("GPU_AV1_TX_SEARCH","full")
    need(prune_flag in ("full","coarse-error") and (prune_flag=="full" or (tx_select==2 and adaptive_inter and reuse_flag=="1")),"TX search requires direct inter TX16 reuse")
    prune_stats=dict(portfolios=0,full_shapes=0,evaluated_shapes=0,root64=0,refined64=0) if prune_flag=="coarse-error" else None
    gpu_motion=os.environ.get("GPU_AV1_EXPERIMENTAL_PARTITION_MOTION","0")
    need(gpu_motion in ("0","1") and (gpu_motion=="0" or (gpu_adaptive and partition_motion and adaptive_inter and radius==16 and visible_geometry==(1920,1080) and not any((deblock_level,deblock_chroma,deblock_sharpness)) and cdef_params is None and restoration is None)),"native GPU integer partition motion profile")
    gpu_fractional=os.environ.get("GPU_AV1_EXPERIMENTAL_PARTITION_FRACTIONAL","0")
    need(gpu_fractional in ("0","1") and (gpu_fractional=="0" or (gpu_motion=="1" and half)),"GPU fractional requires native integer and half-pel")
    motion_flag=os.environ.get("GPU_AV1_MOTION_SEARCH","full")
    need(motion_flag in ("full","sse-best") and (motion_flag=="full" or (half and partition_motion and adaptive_inter and schedule=="0" and os.environ.get("GPU_AV1_EXPERIMENTAL_CODEC_OPERATIONS","0")=="0")),"motion search requires direct half-pel inter")
    motion_prune=dict(leaves=0,full_vectors=0,distinct_vectors=0,evaluated_vectors=0,nonzero_evaluated=0) if motion_flag=="sse-best" else None
    motion_stats=dict(leaves=0,retained_vectors=0,peak_vectors=0,plane_requests=0,plane_hits=0,plane_misses=0) if half and partition_motion and adaptive_inter and schedule=="0" and os.environ.get("GPU_AV1_EXPERIMENTAL_CODEC_OPERATIONS","0")=="0" else None
    try:
        if schedule=="1":
            if workers!="1":os.sched_setaffinity(0,{0})
            from score_scheduler import ScheduledCPU
            cpu_scheduler=ScheduledCPU(native);native=cpu_scheduler
        if gpu_adaptive:
            from adaptive_gpu import AdaptiveGPU
            session=AdaptiveGPU(cubin,native)
            native=session
        elif cubin is not None:
            geom=visible_geometry or native.geometry
            count=len(raw)//(geom[0]*geom[1]*3//2)-len(keys)
            if count:
                if batch:
                    from batch_provider import BatchMotion
                    session=BatchMotion(cubin,native.geometry,native,count,radius,half)
                else:session=ResidentMotion(cubin,native.geometry,max_batches=count,radius=radius)
        m=MotionEncoder(search_provider=session,fast_anchor=fast,compact=compact and fast,radius=radius,rd_zero=rd_zero,half=half) if session and not gpu_adaptive else MotionEncoder(motion_lib,fast_anchor=fast,compact=compact and fast,radius=radius,rd_zero=rd_zero,half=half)
        op_flag=os.environ.get("GPU_AV1_EXPERIMENTAL_CODEC_OPERATIONS","0")
        need(op_flag in ("0","1"),"codec operation flag")
        if op_flag=="1":
            from codec_dispatch import CodecDispatch,CodecNative
            operation_runtime=CodecDispatch()
            native=CodecNative(native,operation_runtime,gpu_adaptive)
            m.operation_runtime=operation_runtime
        if reuse_stats is not None:native.tx_numeric_reuse=reuse_stats
        if motion_stats is not None:native.motion_prediction_stats=motion_stats
        if prune_stats is not None:native.tx_prune_stats=prune_stats
        if motion_prune is not None:native.motion_search_stats=motion_prune
        try:v,y,l=encode(raw,keys,native,m,visible_geometry,directional,adaptive,adaptive_inter,deblock_level,deblock_chroma,deblock_sharpness,partition_motion,tx_select,cdef_params,restoration,intra_tx)
        finally:
            if reuse_stats is not None:del native.tx_numeric_reuse
            if motion_stats is not None:del native.motion_prediction_stats
            if prune_stats is not None:del native.tx_prune_stats
            if motion_prune is not None:del native.motion_search_stats
    except BaseException as primary:
        if session is not None:session.close(primary)
        raise
    finally:
        try:
            if cpu_scheduler is not None:cpu_scheduler.close()
        finally:
            if workers!="1":os.sched_setaffinity(0,previous_affinity)
    device=session.close() if session is not None else None
    result=dict(wall_ms=(time.perf_counter()-t)*1000,search=m.search_metrics,device=device)
    if hw_before is not None:
        report=hw_report()
        report["sse_calls"]-=hw_before["sse_calls"]
        if report["sse_host_ns"] is not None:report["sse_host_ns"]-=hw_before["sse_host_ns"]
        result["hardware"]=report
    if reuse_stats is not None:result["tx_numeric_reuse"]=reuse_stats
    if motion_stats is not None:result["motion_prediction_reuse"]=motion_stats
    if prune_stats is not None:result["tx_search"]=prune_stats
    if motion_prune is not None:result["motion_search"]=motion_prune
    if cpu_scheduler is not None:result["score_scheduler"]=cpu_scheduler.scheduler_report()
    if operation_runtime is not None:result["codec_operations"]=operation_runtime.report()
    return v,y,l,result
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input",required=True,type=Path);p.add_argument("--out-dir",required=True,type=Path)
    p.add_argument("--geometry",choices=("640x384","1920x1088","1920x1080"),required=True)
    p.add_argument("--deblock-level",type=int,choices=range(64),default=0);p.add_argument("--deblock-chroma",type=int,choices=range(64),default=0);p.add_argument("--deblock-sharpness",type=int,choices=range(8),default=0);cg=p.add_mutually_exclusive_group();cg.add_argument("--cdef",type=int,nargs=5,metavar=("DAMP","Y_PRI","Y_SEC","UV_PRI","UV_SEC"));cg.add_argument("--cdef-auto",action="store_true");wg=p.add_mutually_exclusive_group();wg.add_argument("--wiener",type=int,choices=range(1,47));wg.add_argument("--wiener-auto",action="store_true");wg.add_argument("--restoration-auto",action="store_true");wg.add_argument("--sgr-full",nargs=3,type=int,metavar=("SET","XQD0","XQD1"));wg.add_argument("--sgr",nargs=2,type=int,metavar=("SET","XQD"));wg.add_argument("--wiener-yuv",nargs=18,type=int,metavar="COEFF");wg.add_argument("--wiener-2d",nargs=6,type=int,metavar=("V0","V1","V2","H0","H1","H2"));p.add_argument("--intra-tx",action="store_true");p.add_argument("--tx-select",action="store_true");p.add_argument("--tx16",action="store_true");p.add_argument("--partition-motion",action="store_true");p.add_argument("--adaptive-inter",action="store_true");p.add_argument("--adaptive-partition",action="store_true");p.add_argument("--half-pel",action="store_true");p.add_argument("--qindex",type=int,choices=range(128,241,16),default=128);p.add_argument("--directional-intra",action="store_true");p.add_argument("--rd-zero",action="store_true");p.add_argument("--radius",type=int,choices=(16,32),default=16);p.add_argument("--keys",default="0");p.add_argument("--gpu",action="store_true")
    p.add_argument("--legacy-anchor",action="store_true");p.add_argument("--gpu-residual",action="store_true");p.add_argument("--gpu-adaptive",action="store_true")
    a=p.parse_args();geom=tuple(map(int,a.geometry.split("x")));nmax=PROFILES[geom][3]
    frame=geom[0]*geom[1]*3//2;size=a.input.stat().st_size
    need(size%frame==0 and 2<=size//frame<=nmax,"input bounded raw YUV420 size")
    keys=tuple(map(int,a.keys.split(",")))
    need(keys and keys[0]==0 and list(keys)==sorted(set(keys)) and all(0<=i<size//frame for i in keys),"key schedule")
    need(os.sched_getaffinity(0)=={0} or (os.environ.get("GPU_AV1_CPU_WORKERS","1") in ("2","3") and not a.gpu and 0 in os.sched_getaffinity(0)),"pin CPU0 or explicit CPU workers")
    need(not a.gpu_adaptive or (a.gpu and a.adaptive_partition and a.adaptive_inter and not a.gpu_residual),"adaptive GPU requires GPU and adaptive key/inter; excludes fixed batch")
    need(not a.gpu_residual or (a.gpu and not a.legacy_anchor),"GPU residual requires GPU fast path")
    need(not a.partition_motion or a.adaptive_inter,"partition motion requires adaptive inter")
    need(not (a.tx_select or a.tx16) or a.adaptive_inter,"TX select requires adaptive inter")
    need(not a.adaptive_partition or not a.directional_intra,"adaptive key partition requires DC intra; native edge TX not admitted")
    need(not a.adaptive_inter or ((not a.gpu or a.gpu_adaptive) and (not a.half_pel or a.partition_motion) and (geom!=(1920,1080) or ((not a.gpu or a.gpu_adaptive) and not a.deblock_level))),"adaptive inter requires aligned adaptive backend")
    from deblock import config
    config(a.deblock_level,a.deblock_chroma,a.deblock_sharpness)
    scope=bounded_gpu() if a.gpu else None
    before=guard.gpu_snapshot() if a.gpu else None
    d=a.out_dir.resolve();d.mkdir(parents=True,exist_ok=False)
    native,motion,cubin=build(d/"build",a.gpu,a.gpu_residual or a.gpu_adaptive)
    raw=a.input.read_bytes();need(len(raw)==size,"input changed")
    internal=(1920,1088) if geom==(1920,1080) else geom
    v,y,l,metrics=execute(raw,keys,NativeCPU(native,internal,max_frames=nmax,qindex=a.qindex),motion,cubin,not a.legacy_anchor,batch=a.gpu_residual,visible_geometry=geom,radius=a.radius,rd_zero=a.rd_zero,directional=a.directional_intra,half=a.half_pel,adaptive=a.adaptive_partition,adaptive_inter=a.adaptive_inter,deblock_level=a.deblock_level,deblock_chroma=a.deblock_chroma,deblock_sharpness=a.deblock_sharpness,partition_motion=a.partition_motion,tx_select=2 if a.tx16 else a.tx_select,cdef_params="auto" if a.cdef_auto else a.cdef,restoration=("sgr",*a.sgr_full) if a.sgr_full is not None else ("sgr",*a.sgr) if a.sgr is not None else "switchable" if a.restoration_auto else "auto" if a.wiener_auto else a.wiener_yuv if a.wiener_yuv is not None else a.wiener_2d if a.wiener_2d is not None else a.wiener,intra_tx=a.intra_tx,gpu_adaptive=a.gpu_adaptive)
    after=guard.gpu_snapshot(require_idle=False) if a.gpu else None
    report=dict(**({"gpu_adaptive":True} if a.gpu_adaptive else {}),**({"intra_tx":True} if a.intra_tx else {}),**({"wiener":("sgr",*a.sgr_full) if a.sgr_full is not None else ("sgr",*a.sgr) if a.sgr is not None else "switchable" if a.restoration_auto else "auto" if a.wiener_auto else a.wiener_yuv if a.wiener_yuv is not None else a.wiener_2d if a.wiener_2d is not None else a.wiener} if a.sgr_full is not None or a.sgr is not None or a.wiener_yuv is not None or a.restoration_auto or a.wiener_auto or a.wiener is not None or a.wiener_2d is not None else {}),**({"cdef":"auto" if a.cdef_auto else a.cdef} if a.cdef_auto or a.cdef is not None else {}),partition_motion=a.partition_motion,**({"tx_select":True,**({"tx16":True} if a.tx16 else {})} if a.tx_select or a.tx16 else {}),deblock=[a.deblock_level,a.deblock_chroma,a.deblock_sharpness],adaptive_inter=a.adaptive_inter,adaptive_partition=a.adaptive_partition,half_pel=a.half_pel,qindex=a.qindex,directional=a.directional_intra,rd_zero=a.rd_zero,geometry=geom,keys=keys,frames=size//frame,input_sha256=sha(raw),ivf_sha256=sha(v),recon_sha256=sha(y),
                bytes=len(v),level=l["level"],metrics=metrics,before=before,after=after,scope=scope)
    # Publish only after complete encode and successful device cleanup.
    (d/"output.ivf").write_bytes(v);(d/"recon.yuv").write_bytes(y)
    (d/"report.json").write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
    print(json.dumps(report),flush=True)
    signal.setitimer(signal.ITIMER_REAL,0)
if __name__=="__main__":main()
