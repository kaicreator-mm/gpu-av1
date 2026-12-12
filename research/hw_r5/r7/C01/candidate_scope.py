"""Explicit single-worker integration scope for R7 candidate encoding.
Bind before the inherited rolling-reference wrapper. Baseline unaffected.
No GPU context is created by the scope itself; the existing run owns it.
"""
from contextlib import contextmanager
from unittest.mock import patch
from schedule_portfolio import need
from resident_dispatch import bind_deferred

@contextmanager
def candidate_scope(*, double_io, deferred):
    need(type(double_io) is bool and type(deferred) is bool and (double_io or deferred),"explicit candidate")
    import persistent_stream_io as ordered_module
    import wide_frontier_binding as binding_module
    original=binding_module.RollingWaveBinding
    class CandidateBinding(original):
        def __init__(self,device,owner):
            if deferred:bind_deferred(device)
            super().__init__(device,owner)
    from contextlib import ExitStack
    with ExitStack() as stack:
        if double_io:
            from double_ordered_io import DoubleOrderedIO
            stack.enter_context(patch.object(ordered_module,"OrderedIO",DoubleOrderedIO))
        if deferred:
            stack.enter_context(patch.object(binding_module,"RollingWaveBinding",CandidateBinding))
        yield

def run_candidate(source,out,*,double_io,deferred,**kwargs):
    from wide_persistent import run
    need(kwargs.get("stream_ordered_io") is True and kwargs.get("motion_trials") is True
         and kwargs.get("resident_score") is True and kwargs.get("batch_score") is True
         and kwargs.get("route","rolling-motion")=="rolling-motion","candidate codec route")
    context=dict(kwargs.pop("context_info"),r7_double_io=double_io,r7_deferred=deferred)
    with candidate_scope(double_io=double_io,deferred=deferred):
        return run(source,out,context_info=context,**kwargs)
