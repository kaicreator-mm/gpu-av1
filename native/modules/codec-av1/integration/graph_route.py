"""Explicit C02/B05 graph route for D01 continuous CPU/SM70 encoding.
The existing codec owner and registered regional graph own all commits.
No new scheduler, implicit fallback or performance authority.
"""
import os
from unittest.mock import patch
from contextlib import ExitStack
from pathlib import Path
from stream_output import digest_file, need
from filter_session import FilterSession
from direct_frame_binding import DirectFrameBinding


class GraphRoute:
    def __init__(self, assets, control, *, filter_cubin=None, region_session_lib=None, rd_reuse=False, resident_window_lib=None, resident_window=1, direct_handoff=False, fast_projection=False, prediction_reuse=False, gpu_rd_score=False):
        from native_rank import NativeRank
        from region_graph import RegionGraph
        from selected_rate import Entropy
        import rolling_projection
        from rolling_projection import encode_inter
        from filter_boundary import FilterBoundary, ORDER
        import ac_wire
        assets, control = Path(assets), Path(control)
        self.paths = dict(rank=assets/'b05-mode.so', graph=assets/'graph-build/libr5_region_graph.so',
                          bridge=assets/'b04-build/libr5_proposal_bridge.so', entropy=control/'libr5_entropy.so')
        self.device = filter_cubin is not None
        if self.device:
            need(os.environ.get('GPU_AV1_EXPERIMENTAL_LOOP_FILTERS') == '1' and
                 os.environ.get('GPU_AV1_EXPERIMENTAL_FILTER_CHAIN') == '1', 'explicit GPU filter admission')
            from adaptive_gpu import AdaptiveGPU
            self.gpu_factory = AdaptiveGPU
            self.paths.update(cubin=assets/'resident-projection.cubin',
                              resident=assets/'graph-build/libr5_resident_projection.so',
                              handoff=assets/'graph-build/libr5_frame_handoff.so',
                              filter_cubin=Path(filter_cubin))
        if region_session_lib is not None:
            self.paths['region_session']=Path(region_session_lib)
        self.resident_window=None;self.projection_module=rolling_projection
        need(not direct_handoff or (self.device and resident_window_lib is not None),'direct resident route')
        self.direct_handoff=direct_handoff
        need(not gpu_rd_score or (self.device and direct_handoff and resident_window_lib is not None),'GPU RD score route')
        if gpu_rd_score:
            flags=('FRONTIER','COMPACT_WAVES','CHILD_WAVES','RESIDENT_SOURCE','SMALL_SCORE','RESOURCE_POLICY','SERIAL','PARTITION_MOTION')
            need(all(os.environ.get('GPU_AV1_EXPERIMENTAL_'+f,'0')=='0' for f in flags),'GPU RD compact scope')
        self.gpu_rd_score=gpu_rd_score
        self.fast_projection=fast_projection
        self.prediction_reuse=None
        if prediction_reuse:
            from prediction_reuse import PredictionReuse
            self.prediction_reuse=PredictionReuse()
        need((resident_window_lib is not None)==(resident_window in (2,4)) and (resident_window==1 or self.device),'resident window route')
        if resident_window_lib is not None:self.paths['resident_window']=Path(resident_window_lib)
        self.identity = {k:digest_file(v) for k,v in self.paths.items()}
        self.batch = NativeRank(self.paths['rank'])
        self.region_session=None
        if region_session_lib is not None:
            from region_session import RegionSession
            self.region_session=RegionSession(self.paths['region_session']);self.graph=self.region_session
        else:self.graph=RegionGraph(self.paths['graph'])
        self.rd_reuse=None
        if rd_reuse:
            from rd_candidate_reuse import RegionResidualReuse
            self.rd_reuse=RegionResidualReuse(self.graph);self.graph=self.rd_reuse
        self.entropy = Entropy(self.paths['entropy'], ac_wire)
        self.encode_inter = encode_inter; self.boundary = FilterBoundary; self.order = ORDER
        if resident_window_lib is not None:
            from resident_window import ResidentWindow
            self.resident_window=ResidentWindow(self.paths['resident_window'],self.paths['cubin'],resident_window)

    def configure_filter_window(self, frames, window, native_factory):
        need(self.device and not getattr(self,'filter_session',None),'explicit filter window route')
        cubin=self.paths['filter_cubin'].read_bytes()
        self.filter_session=FilterSession(frames=frames,window=window,native_factory=native_factory,
            gpu_factory=lambda native:self.gpu_factory(cubin,native),boundary=self.boundary,order=self.order)

    def finish(self):
        if getattr(self,'filter_session',None): self.filter_session.finish()
        return self.region_session.finish() if getattr(self,'region_session',None) else None

    def abort(self):
        try:
            if getattr(self,'filter_session',None): self.filter_session.abort()
        finally:
            try:
                if getattr(self,'region_session',None): self.region_session.abort()
            finally:
                if getattr(self,'resident_window',None): self.resident_window.abort()

    def check_identity(self):
        need(self.identity == {k:digest_file(v) for k,v in self.paths.items()}, 'graph asset drift')

    def encode(self, raw, plan, chain, native, geometry, *, cdef, restoration, encode_frame):
        args=dict(cdef=cdef,restoration=restoration,encode_frame=encode_frame)
        if not getattr(self,'gpu_rd_score',False) or plan.key:
            return self._encode(raw,plan,chain,native,geometry,**args)
        need(self.device and self.direct_handoff and self.resident_window is not None and
             not getattr(self,'filter_session',None),'GPU RD context ownership')
        import ac_wire
        from gpu_residual_score import GpuResidualScore
        gpu=self.gpu_factory(self.paths['filter_cubin'].read_bytes(),native)
        try:
            score=GpuResidualScore(native,gpu,ac_wire)
            return self._encode(raw,plan,chain,native,geometry,gpu=gpu,score=score,**args)
        except BaseException as exc:
            if not gpu.closed:gpu.close(exc)
            raise

    def _encode(self, raw, plan, chain, native, geometry, *, cdef, restoration, encode_frame,gpu=None,score=None):
        binding=None
        def work():
            nonlocal binding
            window=getattr(self,'resident_window',None)
            if plan.key:
                if window:window.flush()
                return (*encode_frame(raw,0,native,geometry,restoration=restoration),None)
            ref = chain.get(plan.index,plan.generation)
            physical = dict(cubin=self.paths['cubin'], resident=self.paths['resident'],
                            handoff_lib=self.paths['handoff']) if self.device else {}
            fast=getattr(self,'fast_projection',False)
            reuse=getattr(self,'prediction_reuse',None)
            frame_graph=reuse.frame(self.graph,native,ref) if reuse else self.graph
            if window or fast or reuse or score:
                with ExitStack() as stack:
                    if score:stack.enter_context(patch.object(native,'score_candidates',score,create=True))
                    factory=self.projection_module.Portfolio
                    if window:factory=window.portfolio_factory(factory)
                    if fast:
                        from projection_prepare import fast_portfolio
                        factory=fast_portfolio(factory,native)
                    if reuse:factory=frame_graph.portfolio_factory(factory)
                    stack.enter_context(patch.object(self.projection_module,'Portfolio',factory))
                    if getattr(self,'direct_handoff',False):
                        binding=DirectFrameBinding(self.paths['handoff'],raw,ref)
                        stack.enter_context(patch.object(self.projection_module,'handoff',binding))
                    return self.encode_inter(raw,ref,native,self.batch,frame_graph,self.paths['bridge'],restoration=restoration,**physical)
            return self.encode_inter(raw,ref,native,self.batch,self.graph,self.paths['bridge'],
                                     restoration=restoration,**physical)
        (tile,y,ledger,projection),entropy = self.entropy.encode(work)
        if not plan.key:
            need(projection is not None and projection['regions'] == 300 and projection['evaluated'] <= 1200,
                 'actual regional work budget')
            need(projection['graph_computes'] == 600 and projection['graph_commits'] == 300 and
                 projection['graph_proofs'] == 900 and projection['graph_retired'] == 900,
                 'actual regional graph proof extent')
            if self.device:
                d, h = projection['device'], projection['handoff']
                window=getattr(self,'resident_window',None)
                need(d is not None and h is not None,'resident projection terminal proof')
                if window:
                    need(d['frame_complete']==1 and d['reference_reused'] in (0,1),'resident frame completion')
                    frame_upload=(2-d['reference_reused'])*368640
                else:
                    need(d['closed']==1,'resident projection terminal proof')
                    frame_upload=737280
                need(d['waves'] == 300 and
                     d['items'] == projection['ready'] and d['h2d'] == frame_upload + 40*d['items'] and
                     d['launches'] == 3*d['waves'] and d['proofs'] == d['waves'], 'resident projection terminal proof')
                if getattr(self,'direct_handoff',False):
                    need(window is not None and binding is not None,'direct resident route')
                    binding.verify(h)
                else:
                    need(h['context_destroyed'] == 1,'resident projection terminal proof')
            else:
                need(projection.get('device') is None and projection.get('handoff') is None,
                     'unexpected physical projection')
        if getattr(self,'filter_session',None):
            y,filters,window=self.filter_session.process(plan.index,y,ledger,geometry,cdef=cdef,restoration=restoration)
            return tile,y,ledger,dict(projection=projection,entropy=entropy,filters=filters,filter_window=window)
        if gpu is None and self.device:gpu=self.gpu_factory(self.paths['filter_cubin'].read_bytes(),native)
        metrics = None
        try:
            boundary = self.boundary(native,self.order,gpu)
            boundary.begin_frame(0,True,None); boundary.begin_filter_chain(0,y,geometry,self.order)
            y = boundary.deblock(y,geometry,[b['split'] for b in ledger['blocks']],32,24,2,
                                 ledger.get('tx_splits'),ledger.get('tx_grid'))
            pre = y; y = boundary.cdef(y,geometry,ledger['skip_grid'],cdef)
            y = boundary.restoration(y,geometry,restoration,pre)
            boundary.finish_filter_chain(0,y); boundary.publish_frame(0,y)
        except BaseException as exc:
            if gpu is not None: gpu.close(exc)
            raise
        if gpu is not None:
            metrics = gpu.close()
            m = metrics['loop_filters']
            need(metrics['context_destroyed'] and not metrics['cleanup_errors'] and metrics['ac'] == (score.items if score else 0) and
                 m['calls'] == dict(deblock=1,cdef=1,restoration=1) and not m['publication_pending'],
                 'physical filter terminal proof')
        proof=dict(projection=projection,entropy=entropy,filters=boundary.records[0]['chain'],filter_device=metrics)
        if score:proof['rd_score_device']=score.finish(metrics)
        return tile,y,ledger,proof
