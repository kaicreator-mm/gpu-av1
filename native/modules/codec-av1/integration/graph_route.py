"""Explicit C02/B05 graph route for D01 continuous CPU encoding.
The existing codec owner and registered regional graph own all commits.
No new scheduler, CUDA initialization, fallback or performance authority.
"""
from pathlib import Path
from stream_output import digest_file, need


class GraphRoute:
    def __init__(self, assets, control):
        from native_rank import NativeRank
        from region_graph import RegionGraph
        from selected_rate import Entropy
        from rolling_projection import encode_inter
        from filter_boundary import FilterBoundary, ORDER
        import ac_wire
        assets, control = Path(assets), Path(control)
        self.paths = dict(rank=assets/'b05-mode.so', graph=assets/'graph-build/libr5_region_graph.so',
                          bridge=assets/'b04-build/libr5_proposal_bridge.so', entropy=control/'libr5_entropy.so')
        self.identity = {k:digest_file(v) for k,v in self.paths.items()}
        self.batch = NativeRank(self.paths['rank']); self.graph = RegionGraph(self.paths['graph'])
        self.entropy = Entropy(self.paths['entropy'], ac_wire)
        self.encode_inter = encode_inter; self.boundary = FilterBoundary; self.order = ORDER

    def check_identity(self):
        need(self.identity == {k:digest_file(v) for k,v in self.paths.items()}, 'graph asset drift')

    def encode(self, raw, plan, chain, native, geometry, *, cdef, restoration, encode_frame):
        def work():
            if plan.key:
                return (*encode_frame(raw,0,native,geometry,restoration=restoration),None)
            ref = chain.get(plan.index,plan.generation)
            return self.encode_inter(raw,ref,native,self.batch,self.graph,self.paths['bridge'],restoration=restoration)
        (tile,y,ledger,projection),entropy = self.entropy.encode(work)
        if not plan.key:
            need(projection is not None and projection['regions'] == 300 and projection['evaluated'] <= 1200,
                 'actual regional work budget')
            need(projection['graph_computes'] == 600 and projection['graph_commits'] == 300 and
                 projection['graph_proofs'] == 900 and projection['graph_retired'] == 900,
                 'actual regional graph proof extent')
        boundary = self.boundary(native,self.order,None)
        boundary.begin_frame(0,True,None); boundary.begin_filter_chain(0,y,geometry,self.order)
        y = boundary.deblock(y,geometry,[b['split'] for b in ledger['blocks']],32,24,2,
                             ledger.get('tx_splits'),ledger.get('tx_grid'))
        pre = y; y = boundary.cdef(y,geometry,ledger['skip_grid'],cdef)
        y = boundary.restoration(y,geometry,restoration,pre)
        boundary.finish_filter_chain(0,y); boundary.publish_frame(0,y)
        return tile,y,ledger,dict(projection=projection,entropy=entropy,filters=boundary.records[0]['chain'])
