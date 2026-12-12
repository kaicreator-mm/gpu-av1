"""Explicit SM70 numeric RD scoring using the existing compact provider.
CPU DC and GPU AC are predetermined by coefficient shape; errors never
fall back. The existing candidate policy, graph, entropy and commit remain.
"""
from threading import get_ident
from stream_output import need


class GpuResidualScore:
    def __init__(self,native,gpu,ac):
        need(native.geometry==(640,384) and native.qindex==208,'GPU RD profile')
        self.native=native;self.gpu=gpu;self.ac=ac;self.owner=get_ident()
        self.failed=False;self.closed=False;self.calls=0;self.dc=0;self.items=0;self.batches=0
        self.h2d=0;self.d2h=0;self.by_size={16:0,32:0,64:0}

    def __call__(self,n,src,pred,vectors,ordinal):
        need(get_ident()==self.owner and not self.failed and not self.closed,'GPU RD session unavailable')
        try:
            need(n in (16,32,64) and len(src)==len(pred)==n*n and type(vectors) is list and 1<=len(vectors)<=2,'GPU RD extent')
            need(type(ordinal) is int and 0<=ordinal<self.native.max_frames*self.native.blocks_per_frame,'GPU RD ordinal')
            scan=self.ac.scan_for(n);out=[None]*len(vectors);indices=[]
            for i,v in enumerate(vectors):
                self.ac.validate_coeff(v,n)
                if any(v[p] for p in scan[1:]):indices.append(i)
                else:
                    out[i]=self.native.candidates([dict(size=n,qindex=208,ordinal=ordinal,coeff=v,prediction=pred)])[0]
                    self.dc+=1
            if indices:
                result=self.gpu.score_candidates(n,src,pred,[vectors[i] for i in indices],ordinal)
                need(len(result)==len(indices),'GPU RD result extent')
                for i,v in zip(indices,result):
                    out[i]=v
                    if v['status']=='OK':
                        need(v['sse']==self.native.byte_sse(n,src,v['recon']),'GPU RD SSE mismatch')
                count=len(indices);self.items+=count;self.batches+=1;self.by_size[n]+=count
                self.h2d+=8+64*count+2*n*n;self.d2h+=count*(12+n*n)
            need(all(v is not None and v['ordinal']==ordinal and v['status'] in ('OK','NONCONFORMING_ARITHMETIC') for v in out),'GPU RD result identity')
            self.calls+=1
            return out
        except BaseException:
            self.failed=True;raise

    def finish(self,metrics):
        need(get_ident()==self.owner and not self.failed and not self.closed,'GPU RD session unavailable')
        need(self.calls>0 and self.items>0 and self.batches>0,'GPU RD work absent')
        f=metrics['loop_filters']
        need(metrics['context_destroyed'] and not metrics['cleanup_errors'] and metrics['ac']==metrics['compact_ac']==self.items and
             metrics['batches']==metrics['compact_batches']==self.batches and metrics['by_size']==self.by_size and metrics['dc']==0 and
             metrics['upload_bytes']-f['upload_bytes']==self.h2d and metrics['download_bytes']-f['download_bytes']==self.d2h,'GPU RD physical accounting')
        self.closed=True
        return dict(calls=self.calls,dc_cpu=self.dc,ac_gpu=self.items,batches=self.batches,h2d=self.h2d,d2h=self.d2h,
                    by_size=self.by_size.copy(),scope='compact AC scoring; CPU anchor, entropy and commit')
