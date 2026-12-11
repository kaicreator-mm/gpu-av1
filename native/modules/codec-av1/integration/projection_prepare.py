"""Opt-in D01 bounded projection transport; inherited B05 RD/commit policy.

Prepare preserves B05 insertion order, descriptors, canonical coefficient and
SSE checks and digest. Only the per-wave host marshaling and SSE implementation
change. Buffers are private to one Portfolio, with synchronous provider calls.
"""
import ctypes as C
import struct
from stream_output import need


def fast_portfolio(original, native, wire=None):
    if wire is None:
        import projection_portfolio as wire
    need(callable(getattr(native,'byte_sse',None)),'native byte SSE required')

    class FastPortfolio(original):
        def prepare(self,x,y,size,blocks):
            need(size in (32,64) and 1<=len(blocks)<=16,'bounded finalist set')
            self.current={};jobs={};coords={}
            if self.resident:
                need(self.vectors is not None and len(self.vectors)==len(blocks),'resident vector provenance')
            for idx,(src,pred) in enumerate(blocks):
                off=0
                for p,n in enumerate((size,size//2,size//2)):
                    end=off+n*n;s,pr=src[off:end],pred[off:end];off=end
                    need(type(s) is bytes and type(pr) is bytes and len(s)==len(pr)==n*n,'plane extent')
                    k=wire.key(p,x,y,n,pr)
                    if k in jobs:need(jobs[k]==(s,pr),'duplicate identity')
                    jobs[k]=(s,pr)
                    if self.resident:
                        scale=1 if p==0 else 2;dy,dx=self.vectors[idx]
                        coords[k]=(p,x*32//scale,y*32//scale,dx*2//scale,dy*2//scale)
                need(off==len(src)==len(pred),'packed extent')
            count=len(jobs);need(1<=count<=48,'wave cap')
            if not hasattr(self,'_d01_buffers'):
                self._d01_buffers=((wire.Request*48)(),(wire.Response*48)(),(wire.Desc*48)(),
                                   tuple(C.create_string_buffer(4096) for _ in range(48)))
            inputs,outputs,desc,buffers=self._d01_buffers
            for i,(k,(s,pr)) in enumerate(jobs.items()):
                n=k[3]
                # jobs owns both immutable byte strings until synchronous run returns.
                inputs[i]=wire.Request(n,self.q,i,C.cast(C.c_char_p(s),wire.P),C.cast(C.c_char_p(pr),wire.P))
                outputs[i]=wire.Response();outputs[i].recon=C.cast(buffers[i],wire.P);outputs[i].capacity=n*n
                if self.resident:desc[i]=wire.Desc(n,self.q,i,*coords[k])
            if self.resident:need(self.run(self.handle,inputs,desc,outputs,count)==0,'resident projection provider failed')
            else:need(self.run(self.handle,inputs,outputs,count)==0,'projection provider failed')
            self.stats['waves']+=1;self.stats['ready']+=count
            for i,(k,(s,pr)) in enumerate(jobs.items()):
                n=k[3];z=outputs[i]
                need(z.ordinal==i and z.coeff.tx_size==n,'returned identity')
                if z.status:
                    need(z.sse==-1,'rejected result');self.stats['rejects']+=1;result=None
                else:
                    v=[0]*min(n,32)**2
                    for pos,val in zip(self.ac.scan_for(n),z.coeff.scan):v[pos]=val
                    self.ac.validate_coeff(v,n);rec=C.string_at(buffers[i],n*n)
                    need(z.sse==native.byte_sse(n,s,rec),'returned SSE')
                    result=(v,rec,z.sse)
                self.digest.update(repr(k).encode());self.digest.update(struct.pack('<IIi',z.ordinal,z.status,z.sse));self.digest.update(bytes(z.coeff));self.digest.update(b'' if result is None else result[1])
                self.current[k]=(s,pr,result)
    return FastPortfolio
