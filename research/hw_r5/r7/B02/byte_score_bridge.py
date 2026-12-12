"""CPU-only bridge for the existing byte-pixel score_candidates contract.
Use in a future explicitly admitted CPU closed-loop witness, not production.
"""
class ByteScore:
    def __init__(self,native):
        self.native=native
    def __call__(self,n,src,prediction,vectors,ordinal):
        if type(src) is not bytes or type(prediction) is not bytes or len(src)!=n*n or len(prediction)!=n*n or not 1<=len(vectors)<=2:
            raise ValueError("byte score extent")
        pred=list(prediction)
        results=self.native.candidates([dict(size=n,qindex=self.native.qindex,ordinal=ordinal,coeff=v,prediction=pred) for v in vectors])
        if len(results)!=len(vectors):raise RuntimeError("candidate count")
        out=[]
        for r in results:
            if r["ordinal"]!=ordinal or r["status"] not in ("OK","NONCONFORMING_ARITHMETIC"):raise RuntimeError("candidate identity")
            item=dict(r)
            if r["status"]=="OK":
                rec=bytes(r["recon"])
                if len(rec)!=n*n:raise RuntimeError("reconstruction extent")
                item.update(recon=rec,sse=self.native.byte_sse(n,src,rec))
            out.append(item)
        return out
