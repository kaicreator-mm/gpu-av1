"""Explicit single-worker integration scope for R7 candidate encoding.
Bind before the inherited rolling-reference wrapper. Baseline unaffected.
No GPU context is created by the scope itself; the existing run owns it.
"""
from contextlib import contextmanager
from unittest.mock import patch
from schedule_portfolio import need
from resident_dispatch import bind_deferred

@contextmanager
def candidate_scope(*, double_io, deferred, hybrid=False, prepared=False, queued_result=False, packed_pin=None, correlation=False, anchor_cost=False, child_motion=False, anchor_correlation=False):
    need(type(double_io) is bool and type(deferred) is bool and (double_io or deferred or queued_result or packed_pin is not None or anchor_cost or child_motion),"explicit candidate")
    need(type(anchor_correlation) is bool and (not anchor_correlation or anchor_cost and deferred and prepared and not hybrid and not correlation),'anchor correlation requires prepared resident-only route')
    need(type(child_motion) is bool,'explicit child motion')
    need(type(anchor_cost) is bool,'explicit anchor cost overlap')
    need(type(correlation) is bool and (not correlation or hybrid and deferred),'correlation needs hybrid deferred binding')
    need(type(queued_result) is bool and not (queued_result and double_io),"exclusive ordered IO policy")
    if packed_pin is not None:
        from pathlib import Path
        import hashlib
        need(type(packed_pin) is dict and set(packed_pin)=={"path","sha256"},"packed pin schema")
        path=Path(packed_pin["path"])
        need(path.is_absolute() and path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest()==packed_pin["sha256"],"packed library identity")
    need(type(hybrid) is bool and (not hybrid or deferred),"hybrid needs deferred binding")
    need(type(prepared) is bool and (not prepared or deferred),"prepared needs deferred binding")
    import persistent_stream_io as ordered_module
    import wide_frontier_binding as binding_module
    original=binding_module.RollingWaveBinding
    class CandidateBinding(original):
        def __init__(self,device,owner):
            if deferred:
                if correlation:bind_deferred(device,hybrid=True,prepared=prepared,correlation=True)
                elif prepared:bind_deferred(device,hybrid=hybrid,prepared=True)
                elif hybrid:bind_deferred(device,hybrid=True)
                else:bind_deferred(device)
            super().__init__(device,owner)
    from contextlib import ExitStack
    with ExitStack() as stack:
        if child_motion:
            from r7_child_motion import ChildReuseMotionGPU
            import partition_motion_gpu
            stack.enter_context(patch.object(partition_motion_gpu,'PartitionMotionGPU',ChildReuseMotionGPU))
        if double_io:
            from double_ordered_io import DoubleOrderedIO
            stack.enter_context(patch.object(ordered_module,"OrderedIO",DoubleOrderedIO))
        if queued_result:
            from queued_result_io import QueuedResultIO
            stack.enter_context(patch.object(ordered_module,"OrderedIO",QueuedResultIO))
        if packed_pin is not None:
            from packed_anchor_adapter import packed_scope
            import persistent_anchor
            @contextmanager
            def packed(enabled,native,encoder):
                need(enabled is True and native.d01_byte_pixels is True,"packed anchor route")
                with packed_scope(native,encoder.__globals__["ac"],packed_pin["path"],packed_pin["sha256"]) as provider:
                    yield provider
            stack.enter_context(patch.object(persistent_anchor,"anchor_scope",packed))
        if anchor_cost:
            # Use B03's actual verified provider. Its extra correlation marker
            # is disabled in the composite; prepared launches bypass d.invoke.
            from anchor_cost_overlap import candidate_scope as cost_overlap_scope
            if deferred:
                from deferred_anchor_cost import deferred_cost_scope
                stack.enter_context(deferred_cost_scope(correlation=anchor_correlation))
            else:
                stack.enter_context(cost_overlap_scope(correlation=False))
        if deferred:
            stack.enter_context(patch.object(binding_module,"RollingWaveBinding",CandidateBinding))
        yield

def run_candidate(source,out,*,double_io,deferred,hybrid=False,prepared=False,queued_result=False,packed_pin=None,correlation=False,anchor_cost=False,child_motion=False,anchor_correlation=False,**kwargs):
    from wide_persistent import run
    need(kwargs.get("stream_ordered_io") is True and kwargs.get("motion_trials") is True
         and kwargs.get("resident_score") is True and kwargs.get("batch_score") is True
         and kwargs.get("route","rolling-motion")=="rolling-motion","candidate codec route")
    need(packed_pin is None or (kwargs.get("anchor_reuse") is True and kwargs.get("byte_pixels") is True and kwargs.get("cpu_projection")=="avx2"),"packed candidate route")
    if anchor_cost:
        import os
        need(kwargs.get('cost_pin') is not None and kwargs.get('anchor_reuse') is True and kwargs.get('byte_pixels') is True and kwargs.get('key_rd_scale',1)==kwargs.get('inter_rd_scale',1)==1 and os.environ.get('R5_D01_HOST_PROFILE','0')=='0','anchor cost overlap route')
    if child_motion:
        need(kwargs.get('shared_source') is True and kwargs.get('compact_prediction') is True,'child motion resident route')
    context=dict(kwargs.pop("context_info"),r7_double_io=double_io,r7_deferred=deferred)
    if child_motion:context['r7_child_motion']=True
    if hybrid:context['r7_hybrid_small_cpu']=True
    if prepared:context["r7_prepared_launch"]=True
    if anchor_cost:context['r7_anchor_cost']=True
    if anchor_correlation:context['r7_anchor_correlation']=True
    if correlation:context['r7_sampled_overlap']=True
    if queued_result:context["r7_queued_result"]=True
    if packed_pin is not None:context["r7_packed_anchor_sha256"]=packed_pin["sha256"]
    with candidate_scope(double_io=double_io,deferred=deferred,hybrid=hybrid,prepared=prepared,queued_result=queued_result,packed_pin=packed_pin,correlation=correlation,anchor_cost=anchor_cost,child_motion=child_motion,anchor_correlation=anchor_correlation):
        return run(source,out,context_info=context,**kwargs)
