"""Opt-in, synchronous host wall attribution; nested selected spans exclusive.

Includes CUDA API waits in GPU dispatch, not a GPU hardware utilization metric.
Uninstrumented work remains in its closest measured ancestor or unclassified.
No algorithm changes; restore all patched functions even on exceptions.
"""
from contextlib import contextmanager,ExitStack
from functools import wraps
from time import perf_counter_ns
from unittest.mock import patch

class StageProfile:
    def __init__(self,clock=perf_counter_ns):
        self.clock=clock;self.rows={};self.stack=[]
    def wrap(self,fn,name):
        @wraps(fn)
        def call(*a,**kw):
            entry=[self.clock(),0];self.stack.append(entry)
            try:return fn(*a,**kw)
            finally:
                elapsed=self.clock()-entry[0];self.stack.pop()
                row=self.rows.setdefault(name,dict(calls=0,inclusive_ns=0,exclusive_ns=0))
                row["calls"]+=1;row["inclusive_ns"]+=elapsed;row["exclusive_ns"]+=elapsed-entry[1]
                if self.stack:self.stack[-1][1]+=elapsed
        return call
    def report(self,wall_ns):
        assert not self.stack
        total=sum(r["exclusive_ns"] for r in self.rows.values())
        if total>wall_ns:raise RuntimeError("profile wall accounting")
        return dict(schema="hw-r2.host-stage.v1",wall_ns=wall_ns,classified_ns=total,unclassified_ns=wall_ns-total,stages=self.rows,scope="single-thread synchronous selected spans; exclusive relative to selected descendants; instrumentation overhead included; GPU API waits not device execution time")

@contextmanager
def profile_host(enabled):
    if not enabled:
        yield None
        return
    import adaptive_partition as ap
    import tx_tree as tree
    import ac_wire as ac
    from adaptive_gpu import AdaptiveGPU
    from encode_cli import NativeCPU
    profiler=StageProfile()
    targets=[
        (ap,"encode_frame","frame_other"),(ap,"choose_sb","partition_other"),
        (ap,"leaf","leaf_rd_other"),(ap,"prepare_candidates","prepare_other"),
        (ap,"finish_candidates","candidate_finalize_other"),(ap,"rate","rate"),
        (ap,"tx_rows","coefficient_rows_other"),(tree,"options","tx_tree_other"),
        (ac,"encode_txb","coefficient_syntax"),(ac,"entropy","entropy_write"),
        (AdaptiveGPU,"adaptive_anchor","anchor_projection"),
        (NativeCPU,"byte_sse","host_sse"),(AdaptiveGPU,"submit_score_wave","gpu_submit"),
        (AdaptiveGPU,"consume_score_wave","gpu_consume"),
        (AdaptiveGPU,"score_candidates","gpu_compact"),
        (AdaptiveGPU,"partition_search","motion_integer_and_fractional"),
        (AdaptiveGPU,"refine_partition_gpu","motion_consume"),
        (AdaptiveGPU,"publish_frame","frame_publish")]
    with ExitStack() as stack:
        for obj,attr,name in targets:
            stack.enter_context(patch.object(obj,attr,profiler.wrap(getattr(obj,attr),name)))
        start=profiler.clock()
        result={}
        yield result
        result.update(profiler.report(profiler.clock()-start))
