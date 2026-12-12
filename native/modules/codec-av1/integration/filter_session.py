"""Opt-in bounded filter context reuse; one owner thread, no new scheduler."""
from concurrent.futures import ThreadPoolExecutor
from stream_output import need


class FilterSession:
    def __init__(self, *, frames, window, native_factory, gpu_factory, boundary, order):
        need(type(frames) is int and 1 <= frames <= 36000 and window in (2,4), 'filter window extent')
        self.frames=frames; self.window=window; self.native_factory=native_factory
        self.gpu_factory=gpu_factory; self.boundary_factory=boundary; self.order=order
        self.pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix='d01-filter-owner')
        self.gpu=None; self.boundary=None; self.next_index=0; self.start=0; self.closed=False

    def _close(self, primary=None):
        gpu=self.gpu; self.gpu=None; self.boundary=None
        if gpu is None:
            if primary is not None: raise primary
            return None
        if primary is not None:
            gpu.close(primary)
            raise primary
        return gpu.close()

    def _process(self,index,y,ledger,geometry,cdef,restoration):
        try:
            need(index==self.next_index<self.frames,'filter picture order')
            if self.gpu is None:
                self.start=index
                native=self.native_factory()
                self.gpu=self.gpu_factory(native)
                self.boundary=self.boundary_factory(native,self.order,self.gpu)
            j=index-self.start; b=self.boundary; gpu=self.gpu
            # The filter epoch is local, not the normative AV1 DPB.
            b.begin_frame(j,True,None); b.begin_filter_chain(j,y,geometry,self.order)
            y=b.deblock(y,geometry,[x['split'] for x in ledger['blocks']],32,24,2,
                        ledger.get('tx_splits'),ledger.get('tx_grid'))
            pre=y; y=b.cdef(y,geometry,ledger['skip_grid'],cdef)
            y=b.restoration(y,geometry,restoration,pre)
            b.finish_filter_chain(j,y); b.publish_frame(j,y)
            need(gpu.epoch.active is None and gpu.filters.chain is None and
                 gpu.filters.publication is None and not gpu.failed,'filter frame terminal proof')
            need(len(b.records)==j+1,'filter record extent')
            record=b.records[-1]['chain']; self.next_index+=1
            terminal=None
            if j+1==self.window or self.next_index==self.frames:
                terminal=self._close(); m=terminal['loop_filters']
                need(terminal['context_destroyed'] and not terminal['cleanup_errors'] and terminal['ac']==0 and
                     m['calls']==dict(deblock=j+1,cdef=j+1,restoration=j+1) and
                     m['chain_frames']==j+1 and not m['chain_active'] and not m['publication_pending'],
                     'filter window terminal proof')
            return y,record,dict(window_start=self.start,window_index=j,terminal=terminal)
        except BaseException as exc:
            self._close(exc)
            raise

    def process(self,index,y,ledger,geometry,*,cdef,restoration):
        need(not self.closed,'filter session closed')
        try:
            return self.pool.submit(self._process,index,y,ledger,geometry,cdef,restoration).result()
        except BaseException:
            self.abort()
            raise

    def finish(self):
        need(not self.closed,'filter session closed')
        try:
            need(self.next_index==self.frames and self.gpu is None,'incomplete filter session')
        finally:
            self.abort()

    def abort(self):
        if self.closed: return
        self.closed=True
        try:
            if self.gpu is not None:
                terminal=self.pool.submit(self._close).result()
                need(terminal['context_destroyed'] and not terminal['cleanup_errors'],
                     'filter abort cleanup proof')
        finally:
            self.pool.shutdown(wait=True)
