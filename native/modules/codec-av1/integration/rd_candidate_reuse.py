"""Region-scoped exact residual-candidate reuse; no change to motion/RD policy.

Only the existing Portfolio.orig result is memoized. The portfolio's augment,
causal syntax, motion trial selection and native commit execute as before.
"""
import json
import marshal
from threading import get_ident
from time import perf_counter_ns
from stream_output import need


_ATOMS=(int,float,bool,str,bytes,type(None))

def copy_value(value):
    """Copy the bounded built-in residual wire, including mutable syntax rows.

    Flat numeric vectors use list.copy rather than per-element deepcopy.
    Reject unknown object types; never share mutable candidate storage.
    """
    kind=type(value)
    if kind in _ATOMS:return value
    if kind is list:
        if all(type(v) in _ATOMS for v in value):return value.copy()
        return [copy_value(v) for v in value]
    if kind is tuple:
        if all(type(v) in _ATOMS for v in value):return value
        return tuple(copy_value(v) for v in value)
    if kind is dict:
        need(all(type(k) is str for k in value),'candidate record keys')
        return {k:copy_value(v) for k,v in value.items()}
    raise ValueError('unsupported residual record type')


def compile_copy(value):
    """Validate and snapshot once; materialize fresh mutable records per hit.

    The closures own private containers and expose only new mutable copies.
    Atom validation remains on admission, not on every cache hit.
    """
    kind=type(value)
    if kind in _ATOMS:return lambda: value
    if kind is list:
        if all(type(v) in _ATOMS for v in value):return value.copy().copy
        # Entropy rows are (scalar symbol record, flat CDF). Snapshot them
        # as a batch so a cache hit needs no per-symbol recursive dispatch.
        if all(type(r) is tuple and len(r)==2 and type(r[0]) is dict and
               all(type(k) is str and type(v) in _ATOMS for k,v in r[0].items()) and
               type(r[1]) in (list,tuple) and all(type(v) in _ATOMS for v in r[1])
               for r in value):
            rows=[(r.copy(),c.copy() if type(c) is list else c) for r,c in value]
            return lambda:[(r.copy(),c.copy() if type(c) is list else c) for r,c in rows]
        children=tuple(compile_copy(v) for v in value)
        return lambda:[f() for f in children]
    if kind is tuple:
        if all(type(v) in _ATOMS for v in value):return lambda: value
        children=tuple(compile_copy(v) for v in value)
        return lambda:tuple(f() for f in children)
    if kind is dict:
        need(all(type(k) is str for k in value),'candidate record keys')
        if all(type(v) in _ATOMS for v in value.values()):return value.copy().copy
        children=tuple((k,compile_copy(v)) for k,v in value.items())
        return lambda:{k:f() for k,f in children}
    raise ValueError('unsupported residual record type')


class ProfileKeys:
    """Region-local acceleration of the existing canonical JSON context key.

    Marshal v2 is only an in-process lookup alias (never deserialized or
    persisted). It preserves built-in types and avoids reference topology.
    Every new alias is checked by the original strict JSON canonicalizer.
    Different ordering or alias saturation still uses the original key.
    """
    def __init__(self):self.aliases={}

    def key(self,prof):
        try:alias=marshal.dumps(prof,2)
        except (TypeError,ValueError,OverflowError):alias=None
        if alias is not None and alias in self.aliases:return self.aliases[alias]
        profile=json.dumps(prof,sort_keys=True,separators=(',',':'),allow_nan=False)
        need(len(profile)<=131072,'residual context bound')
        if alias is not None and len(alias)<=131072 and len(self.aliases)<12:
            self.aliases[alias]=profile
        return profile


class ResidualMemo:
    def __init__(self, original):
        self.original=original; self.native=None; self.scope=None; self.cache={}; self.profiles=ProfileKeys()
        self.calls=0; self.hits=0; self.misses=0; self.saved_ns=0
        self.lookup_ns=0; self.original_ns=0

    def __call__(self,native,src,pred,n,p,x,y,index,ordinal,prof,rd_zero=False):
        start=perf_counter_ns()
        need(n in (16,32,64) and p in (0,1,2) and index==1 and rd_zero is True,
             'exact inter residual profile')
        need(type(native.qindex) is int and native.qindex==208,'fixed quantizer')
        scope=(x,y,index,native.qindex)
        if self.native is None:self.native=native; self.scope=scope
        need(native is self.native and scope==self.scope,'region residual owner drift')
        raw=bytes(src); prediction=bytes(pred)
        need(len(raw)==len(prediction)==n*n,'residual block extent')
        # Exact bytes and complete coefficient/CDF context, not a lossy hash.
        profile=self.profiles.key(prof)
        key=(n,p,ordinal,raw,prediction,profile)
        self.calls+=1
        if key in self.cache:
            materialize,spent=self.cache[key]
            self.hits+=1;self.saved_ns+=spent
            result=materialize()
            self.lookup_ns+=perf_counter_ns()-start
            return result
        need(len(self.cache)<12,'residual candidate cache bound')
        self.lookup_ns+=perf_counter_ns()-start
        t=perf_counter_ns()
        result=self.original(native,src,pred,n,p,x,y,index,ordinal,prof,rd_zero)
        spent=perf_counter_ns()-t;self.original_ns+=spent
        self.misses+=1
        t=perf_counter_ns();self.cache[key]=(compile_copy(result),spent);self.lookup_ns+=perf_counter_ns()-t
        return result


class RegionResidualReuse:
    def __init__(self, graph):
        self.graph=graph;self.owner=get_ident();self.failed=False;self.closed=False
        self.regions=0;self.calls=0;self.hits=0;self.misses=0;self.peak=0
        self.lookup_ns=0;self.original_ns=0;self.saved_ns=0

    def execute(self,portfolio,x,y,size,blocks,select,commit,**kw):
        need(get_ident()==self.owner and not self.failed and not self.closed,'residual session unavailable')
        original=portfolio.orig; memo=ResidualMemo(original)
        def choose():
            need(portfolio.orig is original,'residual candidate origin drift')
            portfolio.orig=memo
            try:return select()
            finally:portfolio.orig=original
        try:
            result=self.graph.execute(portfolio,x,y,size,blocks,choose,commit,**kw)
            need(memo.calls==memo.hits+memo.misses and memo.calls>0,'residual work accounting')
            self.regions+=1;self.calls+=memo.calls;self.hits+=memo.hits;self.misses+=memo.misses
            self.peak=max(self.peak,len(memo.cache));self.lookup_ns+=memo.lookup_ns
            self.original_ns+=memo.original_ns;self.saved_ns+=memo.saved_ns
            return result
        except BaseException:
            self.failed=True;raise
        finally:
            memo.cache.clear();memo.profiles.aliases.clear()

    def finish(self):
        need(get_ident()==self.owner and not self.failed and not self.closed,'residual session terminal proof')
        need(self.calls==self.hits+self.misses and self.peak<=12,'residual terminal extent')
        self.closed=True
        return dict(regions=self.regions,logical_calls=self.calls,physical_calls=self.misses,hits=self.hits,
                    peak_entries=self.peak,lookup_copy_ns=self.lookup_ns,original_service_ns=self.original_ns,
                    avoided_service_estimate_ns=self.saved_ns,scope='region-local exact residual candidates; avoided time is estimated')
