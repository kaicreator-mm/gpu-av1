"""Reuse P02 native coefficient cost with deferred syntax expansion.
Plain fixed-GOP codec only; native compensated sum must match host binary64.
"""
import ctypes as C
import struct,sys,importlib.util
from contextlib import contextmanager,ExitStack
from time import monotonic_ns
from persistent_coeff import NativeCoeff,Sparse,FIELDS
from schedule_portfolio import need

class Entry(C.Structure):
    _fields_=[('offset',C.c_uint16),('count',C.c_uint16)]
class Profile(C.Structure):
    _fields_=[('entry',(Entry*42)*12),('widths',C.c_uint16*4096),('width_count',C.c_uint16),('skip',C.c_uint8),('sign',C.c_uint8),('inter',C.c_uint8)]
class Cost(C.Structure):
    _fields_=[('bits',C.c_double),('symbols',C.c_uint16),('cul',C.c_uint8),('dc',C.c_uint8)]

def bits(v):return struct.pack('<d',v)

class LazyRows:
    def __init__(self,provider,args,z):
        self.provider=provider;self.args=args;self.z=z;self.expanded=None
    def __iter__(self):
        if self.expanded is None:
            p=self.provider
            need(not p.failed,'native cost session failed')
            try:
                rows,ctx=p.expand(*self.args)
                need(ctx==(self.z.cul,self.z.dc) and len(rows)==self.z.symbols and bits(p.original_rate(rows))==bits(self.z.bits),'native cost expansion parity')
                self.expanded=rows;p.stats['expanded_calls']+=1;p.stats['expanded_symbols']+=len(rows)
            except BaseException:
                p.failed=True;raise
        return iter(self.expanded)

class NativeCost:
    def __init__(self,pin,ap):
        need(sys.version_info[:2] >= (3,12),'native compensated sum requires Python 3.12+')
        self.expander=NativeCoeff(pin,ap);self.ac=ap['ac'];self.original_rate=ap['rate']
        self.cost=self.expander.lib.gav1_coeff_cost;self.cost.argtypes=[C.POINTER(Sparse),C.POINTER(Profile),C.POINTER(Cost)];self.cost.restype=C.c_int
        self.sum=self.expander.lib.gav1_rate_sum;self.sum.argtypes=[C.POINTER(C.c_uint16),C.c_size_t,C.POINTER(C.c_double)];self.sum.restype=C.c_int
        # Verify exact host rate table for every width at session entry.
        z=C.c_double();w=(C.c_uint16*1)()
        for i in range(1,32769):
            w[0]=i;need(self.sum(w,1,C.byref(z))==0 and bits(z.value)==bits(sum([ap['RATE_BITS'][i]])),'native rate table drift')
        self.bridge=None
        if self.expander.path.name.startswith('_d01_cost_bridge.'):
            spec=importlib.util.spec_from_file_location('_d01_cost_bridge',self.expander.path)
            self.bridge=importlib.util.module_from_spec(spec);spec.loader.exec_module(self.bridge)
        self.cache={};self.failed=False
        self.stats=dict(library_sha256=pin['sha256'],cost_calls=0,cost_symbols=0,compact_rate_calls=0,expanded_calls=0,expanded_symbols=0,wall_ns=0)
    def profile(self,p,prof):
        ac=self.ac
        # Reference tables are fixed for the lifetime of one selected Q module.
        # Keep references alive and key on actual table identities, not a
        # potentially incomplete context label. Scalar selectors are explicit.
        tables=(prof['skip_cdf'],prof.get('tx_type_cdf'),prof['eob'],prof['extra'],prof['base_eob'],prof['base'],prof['br'],ac.CDF['dc_sign'][str(int(p!=0))][str(prof['sign_ctx'])],ac.UNIFORM)
        key=(prof['size'],prof['skip_ctx'],prof['sign_ctx'],*(id(x) for x in tables))
        if key in self.cache:return self.cache[key][0]
        need(len(self.cache)<256,'native cost profile bound')
        out=Profile();out.skip=prof['skip_ctx'];out.sign=prof['sign_ctx'];out.inter=int('tx_type_cdf' in prof)
        entries=[(0,out.skip,tables[0])]
        if out.inter:entries.append((1,3,tables[1]))
        entries.extend((2,c,tables[2]) for c in range(5))
        for f,t in zip((3,5,6,7),tables[3:7]):entries.extend((f,int(c),cdf) for c,cdf in t.items())
        entries.append((8,out.sign,tables[7]))
        for f in (4,9,10,11):
            entries.extend((f,c,tables[8]) for c in (range(42) if f==4 else (0,)))
        offsets={}
        for f,c,cdf in entries:
            t=tuple(cdf);need(0<=f<12 and 0<=c<42 and 2<=len(t)<=32 and t[-1]==32768,'native cost CDF')
            if t not in offsets:
                w=[b-a for a,b in zip((0,)+t[:-1],t)];off=out.width_count
                need(min(w)>0 and off+len(w)<=4096,'native cost CDF widths')
                out.widths[off:off+len(w)]=w;out.width_count+=len(w);offsets[t]=Entry(off,len(w))
            out.entry[f][c]=offsets[t]
        value=bytes(out) if self.bridge is not None else out
        self.cache[key]=(value,tables);return value
    def rows(self,v,p,x,y,index,prof):
        need(not self.failed,'native cost session failed')
        try:
            start=monotonic_ns();n=prof['size'];profile=self.profile(p,prof)
            if self.bridge is not None:
                z=Cost(*self.bridge.cost(v,n,profile))
            else:
                self.ac.validate_coeff(v,n)
                values=[v[i] for i in self.ac.scan_for(n)];eob=max((i+1 for i,a in enumerate(values) if a),default=0)
                q=Sparse(n,eob,(C.c_int16*16)(*values));z=Cost()
                need(self.cost(C.byref(q),C.byref(profile),C.byref(z))==0,'native candidate cost')
            need(0<z.symbols<=512 and z.bits>=0,'native candidate cost result')
            self.stats['cost_calls']+=1;self.stats['cost_symbols']+=z.symbols;self.stats['wall_ns']+=monotonic_ns()-start
            return LazyRows(self,(v,p,x,y,index,prof),z),(z.cul,z.dc)
        except BaseException:self.failed=True;raise
    def expand(self,v,p,x,y,index,prof):
        if self.bridge is None:return self.expander.rows(v,p,x,y,index,prof)
        start=monotonic_ns();ac=self.ac;n=prof['size']
        raw,cul,dc=self.bridge.rows(v,n,prof['skip_ctx'],prof['sign_ctx'],int('tx_type_cdf' in prof))
        out=[];ptype=str(int(p!=0))
        for f,s,c,o,pos,level in raw:
            name=FIELDS[f]
            if f==0:cdf=prof['skip_cdf']
            elif f==1:cdf=prof['tx_type_cdf']
            elif f==2:cdf=prof['eob'];name='eob_pt_256' if n==16 else 'eob_pt_1024'
            elif f in (3,5,6,7):cdf=prof[{3:'extra',5:'base_eob',6:'base',7:'br'}[f]][str(c)]
            elif f==8:cdf=ac.CDF['dc_sign'][ptype][str(c)]
            else:cdf=ac.UNIFORM
            ac.append_symbol(out,name,s,cdf,index,x,y,p,c,o,pos,level)
        stats=self.expander.stats;stats['calls']+=1;stats['symbols']+=len(out);stats['wall_ns']+=monotonic_ns()-start
        return out,(cul,dc)
    def rate(self,rows):
        if isinstance(rows,LazyRows):
            need(rows.provider is self and not self.failed,'native cost identity')
            self.stats['compact_rate_calls']+=1;return rows.z.bits
        return self.original_rate(rows)
    def finish(self):
        p=self.expander.finish();s=self.stats
        need(not self.failed and s['cost_calls']==s['compact_rate_calls'] and 0<s['expanded_calls']<=s['cost_calls'] and p['calls']==s['expanded_calls'] and p['symbols']==s['expanded_symbols'],'native cost accounting')
        return dict(s,profiles=len(self.cache),expansion_wall_ns=p['wall_ns'],cpython_bridge=self.bridge is not None)

@contextmanager
def cost_scope(pin,encoder,device=None):
    if pin is None:yield None;return
    ap=encoder.__globals__;provider=NativeCost(pin,ap);old=ap['tx_rows'],ap['rate']
    ap['tx_rows'],ap['rate']=provider.rows,provider.rate
    try:
        with ExitStack() as stack:
            if provider.bridge is not None and hasattr(provider.bridge,'validate_coeff'):
                # The exact pinned extension explicitly exposes this capability.
                # Bind both the selected Q module and the inherited device
                # validator; restore on every exit. No cache of mutable arrays.
                import ac_wire
                from unittest.mock import patch
                modules={provider.ac,ac_wire}
                originals={m:m.validate_coeff for m in modules}
                for m in modules:
                    need(m.DC_ABS_MAX==1023 and m.AC_ABS_MAX==63 and m.scan_for(32)==[0,1,32,64,33,2,3,34,65,96,128,97,66,35,4,5],'native validator profile')
                provider.stats.update(native_validation_calls=0,legacy_validation_calls=0,validation_wall_ns=0)
                def bind(original):
                    def checked(v,n=32):
                        start=monotonic_ns()
                        try:
                            if type(v) in (list,tuple) and type(n) is int:
                                provider.bridge.validate_coeff(v,n);provider.stats['native_validation_calls']+=1
                            else:
                                original(v,n);provider.stats['legacy_validation_calls']+=1
                        except BaseException:provider.failed=True;raise
                        finally:provider.stats['validation_wall_ns']+=monotonic_ns()-start
                    return checked
                for m in modules:stack.enter_context(patch.object(m,'validate_coeff',bind(originals[m])))
                if device is not None:
                    need(device.wave.validate is originals[ac_wire],'native wave validation identity')
                    stack.enter_context(patch.object(device.wave,'validate',ac_wire.validate_coeff))
            if provider.bridge is not None and hasattr(provider.bridge,'rd_choose'):
                provider.stats.update(rd_calls=0,rd_combinations=0,rd_wall_ns=0)
                need('d01_rd_choose' not in ap,'native RD binding already active')
                def rd_choose(groups,coded,skip,lam):
                    start=monotonic_ns()
                    try:
                        chosen=provider.bridge.rd_choose(groups,coded,skip,lam)
                        provider.stats['rd_calls']+=1
                        provider.stats['rd_combinations']+=len(groups[0])*len(groups[1])*len(groups[2])
                        return chosen
                    except BaseException:provider.failed=True;raise
                    finally:provider.stats['rd_wall_ns']+=monotonic_ns()-start
                ap['d01_rd_choose']=rd_choose;stack.callback(ap.pop,'d01_rd_choose')
            if provider.bridge is not None and hasattr(provider.bridge,'portfolio'):
                provider.stats.update(portfolio_calls=0,portfolio_candidates=0,portfolio_wall_ns=0)
                need('d01_portfolio' not in ap,'native portfolio already bound')
                def portfolio(full,n,q):
                    start=monotonic_ns()
                    try:
                        anchor,vectors=provider.bridge.portfolio(full,n,q)
                        provider.stats['portfolio_calls']+=1
                        provider.stats['portfolio_candidates']+=len(vectors)
                        return anchor,vectors
                    except BaseException:provider.failed=True;raise
                    finally:provider.stats['portfolio_wall_ns']+=monotonic_ns()-start
                ap['d01_portfolio']=portfolio;stack.callback(ap.pop,'d01_portfolio')
            yield provider
    finally:ap['tx_rows'],ap['rate']=old
