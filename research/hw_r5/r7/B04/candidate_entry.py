"""Explicit B04 entry for the inherited resident fixed-GOP codec.
No new provider, resource lease, or default policy. Single worker only.
"""
import os
from contextlib import contextmanager
from unittest.mock import patch
from schedule_portfolio import need
from adaptive_portfolio import portfolio_scope

@contextmanager
def candidate_scope():
    import wide_persistent as wp
    original=wp.encode_stream
    def encode(*args,**kw):
        device=kw["device"];encoder=kw["encode_frame"]
        need(device is not None and kw["native"] is device and device.motion_trials,"portfolio resident device")
        with portfolio_scope(encoder,device) as (policy,stats):
            result=original(*args,**kw)
            p=policy.stats
            need(p["calls"]==stats["leaves"]>0 and p["unique"]==stats["distinct_vectors"]
                 and p["retained"]==stats["evaluated_vectors"]
                 and p["pruned"]==p["unique"]-p["retained"]
                 and p["retained"]==stats["leaves"]+stats["nonzero_evaluated"],"portfolio coverage")
            result["r7_motion_portfolio"]=dict(policy=dict(p),search=dict(stats),
                  relative_percent=policy.relative,minimum_gap=policy.gap,
                  scope="lossy SSE screening; not exact RD bound")
            return result
    with patch.object(wp,"encode_stream",encode):yield

def run_candidate(source,out,**kwargs):
    import wide_persistent as wp
    need(kwargs.get("route","rolling-motion")=="rolling-motion"
         and kwargs.get("qindex",208)==208 and kwargs.get("key_rd_scale",1)==1
         and kwargs.get("inter_rd_scale",1)==1
         and all(kwargs.get(k) is True for k in ("motion_trials","resident_score","batch_score","byte_pixels","stream_ordered_io"))
         and not kwargs.get("motion_dedup",False) and os.environ.get("R5_D01_HOST_PROFILE","0")=="0","portfolio candidate route")
    context=dict(kwargs.pop("context_info"))
    need("r7_motion_portfolio" not in context,"portfolio context collision")
    with candidate_scope():
        return wp.run(source,out,context_info=context,**kwargs)
