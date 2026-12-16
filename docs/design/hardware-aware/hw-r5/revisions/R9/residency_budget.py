#!/usr/bin/env python3
"""R9 diagnostic cost bounds, not a production routing policy.

Inputs are measured matched batch service times, in microseconds. Model assumes
one incremental cold cost shared by identical legal resident batches. It does
not establish that this reuse is possible in an actual encoder dependency graph.
"""
import math
import json


def bounds(cpu, resident, cold, target=1.0):
    if not all(math.isfinite(x) and x > 0 for x in (cpu, resident, cold, target)) or cold < resident or target < 1:
        raise ValueError('invalid cost or target')
    overhead = cold - resident
    budget = cpu / target - resident
    return {'target': target, 'resident_speedup': cpu / resident,
            'incremental_cold_us': overhead,
            'extra_budget_per_batch_us': budget,
            'min_batches_to_meet_target': None if budget < 0 or (budget == 0 and overhead > 0) else (1 if overhead == 0 else max(1, math.ceil(overhead / budget)))}


def recovery(ratio, target=1.1):
    if not all(math.isfinite(x) and x > 0 for x in (ratio, target)):
        raise ValueError('invalid throughput ratio')
    # All times are normalized to native elapsed time, not stage service time.
    return {'current_time_native_units': 1 / ratio,
            'target_time_native_units': 1 / target,
            'required_time_reduction_native_units': max(0, 1 / ratio - 1 / target),
            'required_fraction_of_current_time': max(0, 1 - ratio / target)}


def self_test():
    assert bounds(10, 5, 15)['min_batches_to_meet_target'] == 2
    assert bounds(10, 10, 11)['min_batches_to_meet_target'] is None
    assert bounds(10, 10, 10)['min_batches_to_meet_target'] == 1
    assert bounds(10, 11, 12)['min_batches_to_meet_target'] is None
    assert bounds(10, 5, 5, 2)['min_batches_to_meet_target'] == 1
    assert bounds(183.750, 139.195, 2221.180)['min_batches_to_meet_target'] == 47
    assert bounds(183.750, 139.195, 2221.180, 1.1)['min_batches_to_meet_target'] == 75
    assert recovery(1.1)['required_fraction_of_current_time'] == 0
    assert recovery(0.970457)['required_fraction_of_current_time'] > 0.11
    for x in [(0, 1, 2), (1, 2, 1), (float('nan'), 1, 2), (1, 1, 1, .5)]:
        try:
            bounds(*x)
        except ValueError:
            pass
        else:
            raise AssertionError(x)


if __name__ == '__main__':
    self_test()
    print(json.dumps({'scope': 'diagnostic only; source issue #28/7769947806',
                      'hme_misty_255': [bounds(183.750, 139.195, 2221.180, t) for t in (1.0, 1.1)],
                      'native_ablation_recovery': {k: recovery(v) for k, v in [('me', .970457), ('rdoq', .873074), ('combined', .850049)]}}, indent=2))
