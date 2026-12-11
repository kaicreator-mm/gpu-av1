"""Exact legacy-default-stream transaction with cached immutable launch metadata."""
import ctypes as C
from time import monotonic_ns
from expanded_wave import Wave32,MAX_AC,MAX_OUT
from wide_reference import FRAME
from schedule_portfolio import need

class SerialWave32(Wave32):
    def __init__(self,d,spec,validate,prefix=32):
        super().__init__(d,spec,validate,prefix)
        from driver import U,V
        need(prefix==32 and not d.streams,'serial wave default stream scope')
        self.launch_profiles={}
        self.serial=dict(transactions=0,profiles=0,removed_explicit_syncs=0,transfer_ns=0,submit_ns=0,formal_authority=False)
        for count in range(1,MAX_AC+1):
            scratch=d.scratch_bound(self.kernel,count,64)
            d.guard_scratch(scratch,self.in_cap+MAX_OUT+FRAME)
            args=[self.ps[0],self.ps[1],U(count),self.ps[2]]
            params=(V*len(args))(*(C.cast(C.byref(x),V) for x in args))
            self.launch_profiles[count]=(scratch,args,params)
        self.serial['profiles']=len(self.launch_profiles)
    def transfer(self,raw,length,count):
        d=self.d
        need(not d.closed and not d.streams and count in self.launch_profiles and type(raw) is bytes and 0<len(raw)<=self.in_cap and type(length) is int and 0<length<=MAX_OUT,'serial wave transaction')
        scratch,args,params=self.launch_profiles[count]
        need(args[0] is self.ps[0] and args[1] is self.ps[1] and args[3] is self.ps[2] and args[2].value==count,'serial wave parameter identity')
        d.transfer_bound(self.ps[2],FRAME)
        d.guard_scratch(scratch,self.in_cap+MAX_OUT+FRAME)
        t=monotonic_ns()
        d.upload(self.ps[0],raw);d.memset(self.ps[1],255,length)
        d.launch(self.kernel,count,1,1,64,1,1,0,None,params,None)
        d.launches+=1;d.node_executions+=1
        # Blocking D2H on the same default stream orders launch completion.
        # Preserve sentinel/status checks and final context drain.
        data=d.download(self.ps[1],length)
        self.serial['transactions']+=1;self.serial['removed_explicit_syncs']+=1
        self.serial['transfer_ns']+=monotonic_ns()-t
        return data
    def submit(self,requests):
        t=monotonic_ns()
        try:return super().submit(requests)
        finally:self.serial['submit_ns']+=monotonic_ns()-t
    def finish(self,frames,**kw):
        result=super().finish(frames,**kw)
        s=self.serial
        need(s['transactions']==s['removed_explicit_syncs']==result['waves']>0 and s['profiles']==MAX_AC and 0<s['transfer_ns']<=s['submit_ns'],'serial wave evidence')
        return dict(result,serial_wave=dict(s,host_pack_unpack_ns=s['submit_ns']-s['transfer_ns']))
