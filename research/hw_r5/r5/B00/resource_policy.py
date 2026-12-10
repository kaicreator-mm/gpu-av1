"""Prospective owner-approved B00 host paging policy, not workload admission.
Keep the historical strict witness unmodified and replay old receipts strictly.
"""
from host_resource_gate import verify_window, need

POLICY = 'B00_HOST_SWAPIN_OBSERVE_V1'
OWNER_RESOURCE_REF = '#99/7597576566'


def formal_host_window(samples):
    window = verify_window(samples, diagnostic_swapin=True)
    del window['diagnostic_swapin_exception']
    return dict(window, resource_policy=POLICY, owner_resource_ref=OWNER_RESOURCE_REF,
                host_swapin_observed=window['swap_in_pages'] > 0)


def verify_prefix_resource(envelope):
    """Recompute recorded evidence; never promote a historic failed attempt."""
    window = envelope['host_window']
    samples = envelope['resource_samples']
    if 'resource_policy' in window or 'owner_resource_ref' in envelope:
        need(envelope.get('owner_resource_ref') == OWNER_RESOURCE_REF,
             'prefix resource policy authority')
        expected = formal_host_window(samples)
    else:
        expected = verify_window(samples)
    need(window == expected, 'prefix resource witness mismatch')
    c = envelope['cgroup']
    need(c['swap_max'] == c['swap_current'] == 0, 'prefix workload swap')
    return expected
