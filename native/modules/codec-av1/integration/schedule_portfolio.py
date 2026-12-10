"""Finite D01 execution candidates. No device admission or benchmark authority.
The existing codec/scheduler owns execution; this module binds runner knobs.
"""
import hashlib
import json
from dataclasses import dataclass, asdict


def need(ok, msg):
    if not ok:
        raise ValueError(msg)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
                                     allow_nan=False).encode()).hexdigest()


def identity(value, length):
    return type(value) is str and len(value) == length and all(c in '0123456789abcdef' for c in value)


@dataclass(frozen=True)
class Knobs:
    route: str
    filter_window: int = 1
    io_window: int = 1
    native_window: int = 1
    region_cache: bool = False
    rd_reuse: bool = False
    fast_projection: bool = False
    prediction_reuse: bool = False
    resident_window: int = 1
    direct_handoff: bool = False
    gpu_rd_score: bool = False

    def arguments(self):
        args=['--route', self.route, '--filter-window', str(self.filter_window),
              '--io-window', str(self.io_window), '--native-window', str(self.native_window)]
        if self.region_cache:args.append('--region-cache')
        if self.rd_reuse:args.append('--rd-reuse')
        if self.fast_projection:args.append('--fast-projection')
        if self.prediction_reuse:args.append('--prediction-reuse')
        if self.resident_window!=1:args.extend(('--resident-window',str(self.resident_window)))
        if self.direct_handoff:args.append('--direct-handoff')
        if self.gpu_rd_score:args.append('--gpu-rd-score')
        return args

    def asset_key(self):
        need(type(self.fast_projection) is bool and (not self.fast_projection or self.route in ('graph-cpu','graph-sm70')), 'fast projection route')
        need(type(self.rd_reuse) is bool and (not self.rd_reuse or self.route in ('graph-cpu','graph-sm70')), 'RD reuse route')
        need(type(self.region_cache) is bool and (not self.region_cache or self.route in ('graph-cpu','graph-sm70')), 'cache route')
        need(type(self.prediction_reuse) is bool and (not self.prediction_reuse or self.route in ('graph-cpu','graph-sm70')), 'prediction reuse route')
        need(type(self.resident_window) is int and self.resident_window in (1,2,4) and
             (self.resident_window==1 or (self.route=='graph-sm70' and self.filter_window==1)), 'resident window route')
        need(type(self.direct_handoff) is bool and (not self.direct_handoff or self.resident_window!=1), 'direct handoff route')
        need(type(self.gpu_rd_score) is bool and (not self.gpu_rd_score or self.direct_handoff), 'GPU RD score route')
        return self.route+('+cache' if self.region_cache else '')+('+resident' if self.resident_window!=1 else '')


def inventory(*, scope, graph_cpu, sm70, coexistence, host_prefetch, region_cache=False, rd_reuse=False, fast_projection=False, prediction_reuse=False, resident_score=False):
    need(type(scope) is dict and set(scope) == {'head','protocol','source','assets','frames','purpose'}, 'exact scope')
    need(identity(scope['head'],40) and all(identity(scope[k],64) for k in ('protocol','source','assets')), 'scope digest')
    need(type(scope['frames']) is int and 2 <= scope['frames'] <= 36000 and scope['purpose']=='calibration', 'calibration only')
    need(all(type(v) is bool for v in (graph_cpu,sm70,coexistence,host_prefetch,region_cache,rd_reuse,fast_projection,prediction_reuse,resident_score)), 'explicit capabilities')
    need(not sm70 or graph_cpu, 'SM70 graph dependency')
    need(not coexistence or sm70, 'physical coexistence dependency')
    need(not region_cache or graph_cpu, 'cache graph dependency')
    need(not rd_reuse or graph_cpu, 'RD reuse graph dependency')
    need(not fast_projection or graph_cpu, 'fast projection graph dependency')
    need(not prediction_reuse or (graph_cpu and rd_reuse and fast_projection), 'prediction reuse capability dependency')
    need(not resident_score or (sm70 and coexistence and region_cache and rd_reuse), 'resident score capability dependency')
    # No Cartesian product. Keep a cold route for each capability class;
    # compare only two bounded host/context reuse candidates.
    routes=[Knobs('cpu')]
    if graph_cpu:
        routes.append(Knobs('graph-cpu'))
        if host_prefetch:
            routes.append(Knobs('graph-cpu',1,2,2))
    if sm70:
        routes.append(Knobs('graph-sm70'))
        if coexistence and host_prefetch:
            routes.extend((Knobs('graph-sm70',2,2,2),Knobs('graph-sm70',4,2,4)))
    if region_cache:
        routes.append(Knobs('graph-cpu',region_cache=True))
        if sm70:routes.append(Knobs('graph-sm70',region_cache=True))
    if rd_reuse:
        routes.append(Knobs('graph-cpu',region_cache=region_cache,rd_reuse=True))
        if sm70:routes.append(Knobs('graph-sm70',region_cache=region_cache,rd_reuse=True))
    if fast_projection:
        routes.append(Knobs('graph-cpu',region_cache=region_cache,rd_reuse=rd_reuse,fast_projection=True))
        if sm70:routes.append(Knobs('graph-sm70',region_cache=region_cache,rd_reuse=rd_reuse,fast_projection=True))
    if prediction_reuse:
        routes.append(Knobs('graph-cpu',region_cache=region_cache,rd_reuse=True,fast_projection=True,prediction_reuse=True))
        if sm70:routes.append(Knobs('graph-sm70',region_cache=region_cache,rd_reuse=True,fast_projection=True,prediction_reuse=True))
    if resident_score:
        # The actual GPU scoring A/B used exactly these two configurations.
        # Do not silently combine the other independently measured optimizations.
        for gpu in (False,True):
            routes.append(Knobs('graph-sm70',region_cache=True,rd_reuse=True,resident_window=2,direct_handoff=True,gpu_rd_score=gpu))
    rows=[]
    for k in routes:
        row=dict(scope=scope.copy(),knobs=asdict(k),arguments=k.arguments())
        rows.append(dict(row,candidate_id=digest(row)))
    return dict(scope=scope.copy(),candidates=rows,inventory_id=digest(rows),selection=None,
                authority='PREPARATION_ONLY')


def bind_candidate(manifest, candidate_id, *, scope, knobs):
    need(manifest.get('authority')=='PREPARATION_ONLY' and manifest.get('selection') is None,'candidate authority')
    need(manifest.get('scope')==scope and manifest.get('inventory_id')==digest(manifest['candidates']), 'inventory identity')
    rows=manifest['candidates']
    need(1<=len(rows)<=16 and len({r['candidate_id'] for r in rows})==len(rows),'inventory bound')
    matches=[r for r in rows if r['candidate_id']==candidate_id]
    need(len(matches)==1,'unknown candidate')
    row=matches[0]
    knobs.asset_key()
    body={k:v for k,v in row.items() if k!='candidate_id'}
    need(digest(body)==candidate_id and row['scope']==scope and row['knobs']==asdict(knobs) and
         row['arguments']==knobs.arguments(),'candidate mismatch')
    return dict(candidate_id=candidate_id,inventory_id=manifest['inventory_id'],scope=scope.copy(),
                knobs=asdict(knobs),formal_authority=False)


def bind_runtime(manifest, candidate_id, *, head, protocol, source, frames, assets, actual_assets, knobs):
    """Bind a calibration candidate to actual source/route identities, not caller labels."""
    key=knobs.asset_key()
    need(type(assets) is dict and set(assets)<= {'cpu','graph-cpu','graph-sm70','graph-cpu+cache','graph-sm70+cache','graph-sm70+resident','graph-sm70+cache+resident'} and key in assets,
         'route asset manifest')
    need(assets[key]==actual_assets, 'route asset drift')
    graph=actual_assets.get('graph')
    has_cache=type(graph) is dict and 'region_session' in graph
    need(has_cache==knobs.region_cache,'cache asset identity')
    has_resident=type(graph) is dict and 'resident_window' in graph
    need(has_resident==(knobs.resident_window!=1),'resident asset identity')
    scope=dict(head=head,protocol=protocol,source=source,assets=digest(assets),frames=frames,purpose='calibration')
    return bind_candidate(manifest,candidate_id,scope=scope,knobs=knobs)
