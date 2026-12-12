"""Existing CUDA event-stage evidence, scoped to score waves.
Device elapsed sums overlap host submission/wait; no cross-context union.
"""
from measurement import require
KEYS=('validate_pack','h2d_api','sentinel_api','start_event_api','submit_api','end_event_api','wait_api','d2h_api','unmarshal','device_interval')

def score_timing(d):
    t=d['stage_timing'];ns=t['ns']; count=t['count']
    require(type(count) is int and count>0 and count==d['frontier_batches']==d['batches'],'score event coverage')
    require(set(ns)==set(KEYS) and all(type(v) is int and v>=0 for v in ns.values()),'score timing counters')
    require(t['device_interval_is_overlapping'] is True and ns['device_interval']>0,'CUDA event timing')
    host=sum(ns[k] for k in KEYS if k!='device_interval')
    return dict(count=count,host_api_and_pack_ns=host,score_device_event_sum_ns=ns['device_interval'],
                h2d_host_api_ns=ns['h2d_api'],d2h_host_api_ns=ns['d2h_api'],wait_host_api_ns=ns['wait_api'],
                stages_ns=ns,scope=t['scope'],physical_transfer_duration_ns=None,cross_context_overlap_ns=None)

def summarize_score(workers):
    require(len(workers)==3 and all(w.get('score_event_timing') is not None for w in workers),'incomplete CUDA score timing')
    ts=[w['score_event_timing'] for w in workers]
    return dict(waves=sum(t['count'] for t in ts),
                score_device_event_sum_ns=sum(t['score_device_event_sum_ns'] for t in ts),
                host_api_and_pack_sum_ns=sum(t['host_api_and_pack_ns'] for t in ts),
                h2d_host_api_sum_ns=sum(t['h2d_host_api_ns'] for t in ts),
                d2h_host_api_sum_ns=sum(t['d2h_host_api_ns'] for t in ts),
                wait_host_api_sum_ns=sum(t['wait_host_api_ns'] for t in ts),
                scope='sum across GOP/context; not elapsed wall, occupancy, or device engine union',
                physical_transfer_duration_ns=None,cross_context_overlap_ns=None)
