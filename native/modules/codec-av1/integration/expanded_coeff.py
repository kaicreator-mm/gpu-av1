"""Independent expanded coefficient cost/row contract; private selected Q8 only."""
import ctypes as C
from pathlib import Path
from contextlib import contextmanager
from persistent_coeff import Row,FIELDS,OFFSET
from persistent_cost import Profile,Entry,Cost,bits
from schedule_portfolio import need
from stream_output import digest_file
from expanded_score import scan_tables

class ExpandedCoeff:
    def __init__(self,lib,ap,spec,bridge=None,prefix=32):
        need(prefix in (32,64) and (prefix==32 or bridge is None),'expanded cost prefix');self.prefix=prefix;self.cap=prefix*32
        self.path=Path(lib).resolve(strict=True);self.ap=ap;self.ac=ap['ac'];self.original=ap['tx_rows'];self.original_rate=ap['rate']
        self.lib=C.CDLL(str(self.path));self.plan=getattr(self.lib,f'd01_coeff_plan{prefix}');self.cost=getattr(self.lib,f'd01_coeff_cost{prefix}')
        self.plan.argtypes=[C.c_int,C.POINTER(C.c_int32),C.POINTER(C.c_int16),C.c_int,C.c_int,C.c_int,C.POINTER(Row),C.c_size_t,C.POINTER(C.c_size_t),C.POINTER(C.c_uint8),C.POINTER(C.c_uint8)]
        self.cost.argtypes=[C.c_int,C.POINTER(C.c_int32),C.POINTER(C.c_int16),C.POINTER(Profile),C.POINTER(Cost)]
        self.plan.restype=self.cost.restype=C.c_int
        self.scans=scan_tables(spec,prefix);self.scan={n:(C.c_int32*prefix)(*s) for n,s in self.scans.items()}
        need(all(tuple(self.ac.scan_for(n))==s for n,s in self.scans.items()),'expanded cost scan scope')
        need(self.ap['T']['offset16']==OFFSET and self.ac.CDF['dct_dct_context']['coeff_base_ctx_offset_tx32']==self.ac.CDF['dct_dct_context']['coeff_base_ctx_offset_tx64']==OFFSET,'expanded cost contexts')
        self.cache={};self.buffer=(Row*self.cap)();self.stats=dict(library_sha256=digest_file(self.path),cost_calls=0,row_calls=0,rows=0)
        self.bridge=None;self.bridge_profiles={}
        if bridge is not None:
            import importlib.util
            self.bridge_path=Path(bridge).resolve(strict=True)
            ms=importlib.util.spec_from_file_location('_d01_expanded_cost',self.bridge_path)
            self.bridge=importlib.util.module_from_spec(ms);ms.loader.exec_module(self.bridge)
            self.domains={n:self.bridge.domain(n,s) for n,s in self.scans.items()}
            self.stats['bridge_sha256']=digest_file(self.bridge_path)
    def packed(self,v,n):
        self.ac.validate_coeff(v,n)
        return (C.c_int16*self.prefix)(*(v[i] for i in self.scans[n]))
    def profile(self,p,prof):
        tables=(prof['skip_cdf'],prof.get('tx_type_cdf'),prof['eob'],prof['extra'],prof['base_eob'],prof['base'],prof['br'],self.ac.CDF['dc_sign'][str(int(p!=0))][str(prof['sign_ctx'])],self.ac.UNIFORM)
        key=(prof['size'],prof['skip_ctx'],prof['sign_ctx'],*(id(x) for x in tables))
        if key in self.cache:return self.cache[key][0]
        need(len(self.cache)<256 and prof.get('offset',OFFSET)==OFFSET,'expanded cost profile bound')
        out=Profile();out.skip=prof['skip_ctx'];out.sign=prof['sign_ctx'];out.inter=int('tx_type_cdf' in prof)
        entries=[(0,out.skip,tables[0]),*( (2,c,tables[2]) for c in range(6 if self.prefix==32 else 7))]
        if out.inter:entries.append((1,3,tables[1]))
        for f,t in zip((3,5,6,7),tables[3:7]):entries.extend((f,int(c),cdf) for c,cdf in t.items())
        entries.append((8,out.sign,tables[7]))
        for f in (4,9,10,11):entries.extend((f,c,tables[8]) for c in (range(42) if f==4 else (0,)))
        offsets={}
        for f,c,cdf in entries:
            t=tuple(cdf);need(0<=c<42 and 2<=len(t)<=32 and t[-1]==32768,'expanded CDF')
            if t not in offsets:
                w=[b-a for a,b in zip((0,)+t[:-1],t)];off=out.width_count
                need(min(w)>0 and off+len(w)<=4096,'expanded CDF widths')
                out.widths[off:off+len(w)]=w;out.width_count+=len(w);offsets[t]=Entry(off,len(w))
            out.entry[f][c]=offsets[t]
        self.cache[key]=(out,tables);return out
    def numeric(self,v,p,prof):
        n=prof['size'];z=Cost()
        profile=self.profile(p,prof)
        if self.bridge is None:
            need(self.cost(n,self.scan[n],self.packed(v,n),C.byref(profile),C.byref(z))==0,'expanded numeric cost')
        else:
            k=id(profile)
            if k not in self.bridge_profiles:self.bridge_profiles[k]=(profile,self.bridge.profile(bytes(profile)))
            z=Cost(*self.bridge.cost(v,self.domains[n],self.bridge_profiles[k][1]))
        need(0<z.symbols<=self.cap and z.bits>=0,'expanded numeric cost result')
        self.stats['cost_calls']+=1;return z
    def rows(self,v,p,x,y,index,prof):
        n=prof['size'];w=C.c_size_t();cul=C.c_uint8();dc=C.c_uint8()
        need(self.plan(n,self.scan[n],self.packed(v,n),prof['skip_ctx'],prof['sign_ctx'],int('tx_type_cdf' in prof),self.buffer,self.cap,C.byref(w),C.byref(cul),C.byref(dc))==0 and 0<w.value<=self.cap,'expanded native rows')
        out=[];ac=self.ac
        for i in range(w.value):
            r=self.buffer[i];f,s,c=r.field,r.symbol,r.context;need(0<=f<len(FIELDS),'expanded row field')
            name=FIELDS[f]
            if f==0:cdf=prof['skip_cdf']
            elif f==1:cdf=prof['tx_type_cdf']
            elif f==2:cdf=prof['eob'];name='eob_pt_256' if n==16 else 'eob_pt_1024'
            elif f in (3,5,6,7):cdf=prof[{3:'extra',5:'base_eob',6:'base',7:'br'}[f]][str(c)]
            elif f==8:cdf=ac.CDF['dc_sign'][str(int(p!=0))][str(c)]
            else:cdf=ac.UNIFORM
            ac.append_symbol(out,name,s,cdf,index,x,y,p,c,r.ordinal,r.position,r.level)
        self.stats['row_calls']+=1;self.stats['rows']+=len(out);return out,(cul.value,dc.value)

class ExpandedLazy:
    """Exact numeric costs for all candidates; syntax only for consumed rows."""
    def __init__(self,provider):
        self.provider=provider;self.original_rate=provider.original_rate;self.failed=False
        self.stats=dict(cost_calls=0,cost_symbols=0,compact_rate_calls=0,expanded_calls=0,expanded_symbols=0)
    def rows(self,v,p,x,y,index,prof):
        from persistent_cost import LazyRows
        need(not self.failed,'expanded cost unavailable')
        try:
            z=self.provider.numeric(v,p,prof)
            self.stats['cost_calls']+=1;self.stats['cost_symbols']+=z.symbols
            return LazyRows(self,(tuple(v),p,x,y,index,prof),z),(z.cul,z.dc)
        except BaseException:self.failed=True;raise
    def expand(self,*args):
        return self.provider.rows(*args)
    def rate(self,rows):
        from persistent_cost import LazyRows
        if isinstance(rows,LazyRows):
            need(rows.provider is self and not self.failed,'expanded lazy identity')
            self.stats['compact_rate_calls']+=1;return rows.z.bits
        return self.original_rate(rows)
    def finish(self):
        p=self.provider;s=self.stats
        need(not self.failed and s['cost_calls']==s['compact_rate_calls']==p.stats['cost_calls'] and 0<s['expanded_calls']<=s['cost_calls'] and p.stats['row_calls']==s['expanded_calls'] and p.stats['rows']==s['expanded_symbols'] and digest_file(p.path)==p.stats['library_sha256'],'expanded lazy accounting')
        extra={}
        if p.bridge is not None:
            need(digest_file(p.bridge_path)==p.stats['bridge_sha256'] and len(p.bridge_profiles)==len(p.cache),'expanded cost bridge identity')
            extra=dict(bridge_sha256=p.stats['bridge_sha256'],bridge_profiles=len(p.bridge_profiles))
        return dict(s,library_sha256=p.stats['library_sha256'],profiles=len(p.cache),**extra)

@contextmanager
def expanded_cost_scope(lib,encoder,spec,bridge=None,prefix=32):
    from unittest.mock import patch
    ap=encoder.__globals__;provider=ExpandedLazy(ExpandedCoeff(lib,ap,spec,bridge=bridge,prefix=prefix))
    with patch.dict(ap,{'tx_rows':provider.rows,'rate':provider.rate}):
        yield provider
