"""Host-mediated graph callback seam; no new scheduler or CUDA authority."""
import ctypes as C
import json,struct
from pathlib import Path
from hashlib import sha256
CB=C.CFUNCTYPE(C.c_int,C.c_uint,C.c_void_p,C.c_size_t,C.c_void_p,C.c_size_t)
def need(ok,msg):
    if not ok:raise RuntimeError(msg)
def wire(portfolio):
    # Retain actual coefficients, reconstructed samples, SSE and prediction
    # identity. The selected RD callback verifies the complete published wire.
    rows=[]
    for key,(s,p,r) in sorted(portfolio.current.items()):
        rows.append([key,sha256(s).hexdigest(),sha256(p).hexdigest(),None if r is None else [r[0],r[1].hex(),r[2]]])
    payload=json.dumps(rows,separators=(",",":")).encode()
    need(len(payload)+4<=262144,"bounded finalist wire")
    return struct.pack("<I",len(payload))+payload+bytes(262140-len(payload))
class RegionGraph:
    def __init__(self,path):
        self.lib=C.CDLL(str(Path(path).resolve()))
        self.f=self.lib.r5_region_graph
        self.f.argtypes=[C.c_void_p,C.c_size_t,CB,C.c_uint,C.POINTER(C.c_uint64),C.c_size_t]
        self.f.restype=C.c_int
    def execute(self,portfolio,x,y,size,blocks,select,commit,rewritten=False,inject=False):
        extent=size*size*3//2
        data=b"".join(s+p for s,p in blocks)
        need(1<=len(blocks)<=4 and len(data)==len(blocks)*2*extent,"input extent")
        errors=[];seen=[];choice=None
        @CB
        def callback(stage,inp,n,out,m):
            nonlocal choice
            try:
                raw=C.string_at(inp,n)
                need(stage==len(seen)+1,"callback order")
                seen.append(stage)
                if stage==1:
                    need(raw==data and m==262144,"published packed input")
                    group=[(raw[i:i+extent],raw[i+extent:i+2*extent]) for i in range(0,n,2*extent)]
                    portfolio.prepare(x,y,size,group)
                    payload=wire(portfolio)
                    C.memmove(out,payload,m)
                elif stage==2:
                    need(raw==wire(portfolio) and m==8,"published actual projection")
                    choice=select()
                    need(type(choice) is int and 0<=choice<len(blocks),"winner ordinal")
                    if inject:raise RuntimeError("injected after actual RD selection")
                    C.memmove(out,struct.pack("<Q",choice),8)
                else:
                    need(stage==3 and raw==struct.pack("<Q",choice) and m==0,"actual ordered decision")
                    commit(choice)
                return 0
            except BaseException as e:
                errors.append(e);return 1
        src=C.create_string_buffer(data);result=(C.c_uint64*8)()
        rc=self.f(src,len(data),callback,int(rewritten),result,8)
        if errors:
            if inject:need(rc!=0 and seen==[1,2] and not any(result),"injected RD must not commit")
            raise errors[0]
        need(rc==0 and seen==[1,2,3],"graph execution")
        stats=dict(zip(("computes","commits","proofs","retired","certificates","resident_bytes","optimizer_selected_rewrite","executed_rewrite"),result))
        need(tuple(result[:5])==(2,1,3,3,1),"graph proof")
        return stats
