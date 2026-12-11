"""Explicit scoped host attribution on the real selected fixed-GOP path."""
from contextlib import contextmanager,ExitStack
from unittest.mock import patch
from schedule_portfolio import need

@contextmanager
def host_profile(enabled,encoder,device,native):
    if not enabled:
        yield encoder,None;return
    from host_stage_profile import StageProfile
    ap=encoder.__globals__;ac=ap['ac'];prof=StageProfile();result={}
    with ExitStack() as stack:
        for name,stage in (('choose_sb','partition_other'),('leaf','leaf_other'),('prepare_candidates','prepare_other'),('finish_candidates','finalize_other'),('rate','rate'),('tx_rows','coeff_cost')):
            old=ap[name];stack.callback(ap.__setitem__,name,old);ap[name]=prof.wrap(old,stage)
        stack.enter_context(patch.object(ac,'entropy',prof.wrap(ac.entropy,'entropy')))
        for name,stage in (('adaptive_anchor','anchor_projection'),('byte_sse','host_sse'),('predict_partition','prediction')):
            stack.enter_context(patch.object(native,name,prof.wrap(getattr(native,name),stage)))
        if device is not None:
            for name,stage in (('submit_score_wave','gpu_submit'),('consume_score_wave','gpu_consume'),('partition_search','motion_search'),('refine_partition_gpu','motion_consume'),('stage_source','source_stage'),('publish_frame','publish')):
                stack.enter_context(patch.object(device,name,prof.wrap(getattr(device,name),stage)))
        start=prof.clock()
        yield prof.wrap(encoder,'frame_other'),result
        result.update(prof.report(prof.clock()-start))
        need(result['stages']['frame_other']['calls']>0,'profile frame coverage')
