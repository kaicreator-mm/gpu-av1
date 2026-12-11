"""Reuse immutable leaf snapshots and selected-only metadata on the expanded ABI."""
from contextlib import contextmanager
from unittest.mock import patch
from schedule_portfolio import need

def verify_leaf(leaf,meta):
    need(leaf['leaves']>0 and leaf['snapshots']==3*leaf['leaves'] and leaf['header_reuses']*3==leaf['plane_consumers'],'expanded leaf accounting')
    need(leaf['plane_consumers']-leaf['snapshots']==leaf['avoided_extractions']>0,'expanded leaf reuse')
    need(meta['predictions']==leaf['plane_consumers'] and meta['selected_predictions']==leaf['snapshots'] and 0<meta['selected_hashes']<=meta['pixel_predictions']<=meta['predictions'],'expanded metadata accounting')
    need(meta['prefix_checks']>0 and meta['dense_positions_avoided']>=224*meta['prefix_checks'],'expanded32 prefix accounting')
    return dict(leaf_reuse=dict(leaf),metadata=dict(meta),hashes_avoided=meta['pixel_predictions']-meta['selected_hashes'])

@contextmanager
def leaf_scope(native,enabled):
    need(type(enabled) is bool,'expanded leaf flag')
    if not enabled:yield None;return
    need(native.qindex==8 and native.frontier_enabled is True and native.motion_trials is True,'expanded leaf scope')
    leaf=dict(leaves=0,snapshots=0,plane_consumers=0,avoided_extractions=0,header_reuses=0)
    meta=dict(predictions=0,pixel_predictions=0,selected_predictions=0,selected_hashes=0,prefix_checks=0,dense_positions_avoided=0)
    receipt={}
    with patch.multiple(native,create=True,d01_byte_pixels=True,d01_leaf_reuse=leaf,d01_leaf_metadata=meta):
        yield receipt
        receipt.update(verify_leaf(leaf,meta))
