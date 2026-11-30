"""Finite single-thread event scheduler for X07-A, not a video encoder."""
from copy import deepcopy
from primitives import Invalid, require, integer, fields, array

FRAME_EVENTS=set('SOURCE START PIXELS METADATA PAYLOAD WORK_DONE PUBLISH EMIT RELEASE_OUTPUT CANCEL FAIL DRAIN'.split())
SESSION_EVENTS={'TICK','CLOSE','SESSION_DESTROYED'}
RECOVERY_EVENTS={'DRAIN','RELEASE_OUTPUT','SESSION_DESTROYED','CLOSE'}
TERMINAL={'SUCCESS','FAILED_DRAINED'}

def tape(v,n,cap,recovery=False):
    for e in array(v,0,cap):
        require(type(e) is dict and type(e.get('kind')) is str)
        kind=e['kind']
        require(kind in (RECOVERY_EVENTS if recovery else FRAME_EVENTS|SESSION_EVENTS))
        fields(e,('kind','generation','frame','epoch') if kind in FRAME_EVENTS else ('kind','generation'))
        integer(e['generation'],1,65535)
        if kind in FRAME_EVENTS:
            integer(e['frame'],0,n-1); integer(e['epoch'],1,8)
    return v

def reject(q,reason):
    def length(k):
        if not isinstance(q,dict):return None
        if k not in q:return 0 if k=='recovery' else None
        return len(q[k]) if type(q[k]) is list else None
    return dict(admission=reason,initial=None,events=[],epilogue=None,final=None,recovery_admission='NOT_ELIGIBLE' if isinstance(q,dict) and 'recovery' in q else 'NOT_REQUESTED',recovery_events=[],recovery_epilogue=None,initial_unprocessed=length('events'),recovery_unprocessed=length('recovery'))

class GraphError(ValueError): pass
class CapacityError(ValueError): pass

class Scheduler:
    def __init__(self,q):
        fields(q,('generation','plans','events','frame_pool','max_reader_leases','max_output_leases','max_active_work','max_completed_pending','event_limit','tick_limit','drain_tick_limit'),('recovery',))
        self.q=q
        self.g=integer(q['generation'],1,65535)
        self.n=len(array(q['plans'],1,8))
        for k,lo,hi in [('frame_pool',1,8),('max_reader_leases',0,32),('max_output_leases',1,8),('max_active_work',1,8),('max_completed_pending',1,8),('event_limit',1,128),('tick_limit',1,32),('drain_tick_limit',1,16)]:
            integer(q[k],lo,hi)
        tape(q['events'],self.n,128)
        for p in q['plans']:
            fields(p,('generation','reads','refresh_mask','extra_deps'))
            integer(p['generation'],1,65535);integer(p['refresh_mask'],0,15)
            for s in array(p['reads'],0,4):integer(s,0,3)
            for d in array(p['extra_deps'],0,7):integer(d,0,self.n-1)
        projected=[None]*4
        self.reads=[];self.deps=[];self.masks=[]
        for i,p in enumerate(q['plans']):
            rs=p['reads'];ds=p['extra_deps']
            if p['generation']!=self.g or rs!=sorted(set(rs)) or ds!=sorted(set(ds)) or any(d>=i for d in ds) or any(projected[s] is None for s in rs):
                raise GraphError()
            self.reads.append(sorted({projected[s] for s in rs}))
            self.deps.append(ds[:]);self.masks.append(p['refresh_mask'])
            for s in range(4):
                if p['refresh_mask'] & (1<<s):projected[s]=i
        if self.n>min(q['frame_pool'],q['max_output_leases'],q['max_completed_pending']) or sum(map(len,self.reads))>q['max_reader_leases']:
            raise CapacityError()
        self.mode='NORMAL';self.reason=None;self.origin=None
        self.slots=[None]*4;self.output=[];self.next_publish=0;self.next_emit=0
        self.tick=0;self.drain_ticks=0;self.ip=0;self.rp=0
        self.frames=[]
        self.released=set();self.drained=set()
        for i in range(self.n):
            self.frames.append(dict(id=i,epoch=i+1,status='PLANNED',source=False,pixels=False,metadata=False,payload=False,published=False,work='NONE',alias_count=0,reader_count=0,held_reads=self.reads[i][:],output='RESERVED',completed_pending='RESERVED',retired=False))
        self.sweep()

    def active(self):return sum(f['work']=='OUTSTANDING' for f in self.frames)
    def outputs_held(self):return any(f['output']=='HELD' for f in self.frames)
    def fully_drained(self):return not self.active() and not self.outputs_held() and not any(f['held_reads'] for f in self.frames)
    def close_ready(self):
        return self.next_emit==self.n and self.fully_drained() and all(f['status']=='EMITTED' for f in self.frames)
    def dep_ready(self,i):
        return all(self.frames[j]['published'] and self.frames[j]['pixels'] and self.frames[j]['metadata'] for j in self.reads[i]) and all(self.frames[j]['published'] for j in self.deps[i])
    def frontier(self):
        if self.mode!='NORMAL':return []
        return [i for i,f in enumerate(self.frames) if f['status']=='PLANNED' and f['source'] and self.dep_ready(i)]
    def diagnostics(self):
        if self.mode in TERMINAL:return []
        if self.mode!='NORMAL':
            return ['WAIT_DRAIN'] if self.active() or self.outputs_held() else ['IDLE_CLOSE_READY']
        result=[]
        if self.frontier():result.append('READY_START' if self.active()<self.q['max_active_work'] else 'WAIT_RESOURCE')
        if any(f['status']=='PLANNED' and not f['source'] for f in self.frames) or self.active() or self.outputs_held():result.append('WAIT_EXTERNAL')
        if any(f['status'] in ('COMPLETE','PUBLISHED') for f in self.frames):result.append('WAIT_ORDER')
        if self.close_ready():result.append('IDLE_CLOSE_READY')
        return result
    def sweep(self):
        for f in self.frames:
            i=f['id'];f['alias_count']=self.slots.count(i)
            f['reader_count']=sum(i in g['held_reads'] for g in self.frames)
            if f['status'] in ('EMITTED','ABORTED') and not f['alias_count'] and not f['reader_count'] and f['output']=='NONE' and f['completed_pending']=='NONE' and f['work']!='OUTSTANDING':
                f['retired']=True
    def snapshot(self):
        return deepcopy(dict(mode=self.mode,abort_reason=self.reason,abort_origin=self.origin,tick=self.tick,drain_ticks=self.drain_ticks,
          next_publish=self.next_publish,next_emit=self.next_emit,initial_processed=self.ip,recovery_processed=self.rp,
          active_count=self.active(),active_remaining=self.q['max_active_work']-self.active() if self.mode=='NORMAL' else 0,slots=self.slots,
          ordered_output=self.output,dependency_frontier=self.frontier(),diagnostics=self.diagnostics(),retired=[f['id'] for f in self.frames if f['retired']],frames=self.frames))
    def abort(self,reason,origin=None):
        if self.mode!='NORMAL':return
        self.mode='ABORTING';self.reason=reason;self.origin=origin
        self.slots=[None]*4
        for f in self.frames:
            if f['status']!='EMITTED':
                f['status']='ABORTED';f['output']='NONE';f['completed_pending']='NONE'
            if f['work']!='OUTSTANDING':f['held_reads']=[]
        self.sweep()
    def destroy(self):
        for f in self.frames:
            if f['work']=='OUTSTANDING':f['work']='DRAINED'
            f['held_reads']=[];f['output']='NONE'
        self.mode='FAILED_DRAINED'
    def event(self,e):
        k=e['kind']; i=e.get('frame'); f=self.frames[i] if i is not None else None
        if e['generation']!=self.g or (f is not None and e['epoch']!=f['epoch']):return 'STALE_ID'
        if self.mode in TERMINAL:return 'INVALID_TRANSITION'
        if self.mode!='NORMAL' and k not in RECOVERY_EVENTS|{'TICK'}:return 'INVALID_TRANSITION'
        if k=='SOURCE':
            if f['status']!='PLANNED' or f['source']:return 'INVALID_TRANSITION'
            f['source']=True
        elif k=='START':
            if f['status']!='PLANNED':return 'INVALID_TRANSITION'
            if not f['source'] or not self.dep_ready(i):return 'NOT_READY'
            if self.active()>=self.q['max_active_work']:return 'CAPACITY_WAIT'
            f['status']='RUNNING';f['work']='OUTSTANDING'
        elif k in ('PIXELS','METADATA','PAYLOAD'):
            field=k.lower()
            if f['status']!='RUNNING' or f['work']!='OUTSTANDING' or f[field]:return 'INVALID_TRANSITION'
            f[field]=True
        elif k=='WORK_DONE':
            if f['status']!='RUNNING' or f['work']!='OUTSTANDING':return 'INVALID_TRANSITION'
            if not all(f[x] for x in ('pixels','metadata','payload')):return 'NOT_READY'
            f['work']='COMPLETED';f['status']='COMPLETE';f['held_reads']=[];f['completed_pending']='OCCUPIED'
        elif k=='PUBLISH':
            if f['status']!='COMPLETE':return 'INVALID_TRANSITION'
            if i!=self.next_publish:return 'NOT_READY'
            for s in range(4):
                if self.masks[i] & (1<<s):self.slots[s]=i
            f['status']='PUBLISHED';f['published']=True;self.next_publish+=1
        elif k=='EMIT':
            if f['status']!='PUBLISHED':return 'INVALID_TRANSITION'
            if i!=self.next_emit:return 'NOT_READY'
            f['status']='EMITTED';f['output']='HELD';f['completed_pending']='NONE';self.next_emit+=1;self.output.append(i)
        elif k=='RELEASE_OUTPUT':
            if i in self.released:return 'DOUBLE_RELEASE'
            if f['status']!='EMITTED' or f['output']!='HELD':return 'INVALID_TRANSITION'
            f['output']='NONE';self.released.add(i)
        elif k in ('CANCEL','FAIL'):
            if f['status']=='EMITTED':return 'INVALID_TRANSITION'
            self.abort(k,i)
        elif k=='DRAIN':
            if self.mode not in ('ABORTING','QUARANTINED'):return 'INVALID_TRANSITION'
            if i in self.drained:return 'DOUBLE_RELEASE'
            if f['work']!='OUTSTANDING':return 'INVALID_TRANSITION'
            f['work']='DRAINED';f['held_reads']=[];self.drained.add(i)
        elif k=='TICK':
            if self.mode=='QUARANTINED':return 'INVALID_TRANSITION'
            if self.mode=='NORMAL':
                self.tick+=1
                if self.tick>=self.q['tick_limit']:self.abort('DEADLINE')
            else:
                self.drain_ticks+=1
                if self.drain_ticks>=self.q['drain_tick_limit'] and (self.active() or self.outputs_held()):self.mode='QUARANTINED'
        elif k=='CLOSE':
            if self.mode=='NORMAL':
                if not self.close_ready():return 'NOT_READY'
                self.slots=[None]*4;self.mode='SUCCESS'
            else:
                if not self.fully_drained():return 'NOT_READY'
                self.mode='FAILED_DRAINED'
        elif k=='SESSION_DESTROYED':
            if self.mode not in ('ABORTING','QUARANTINED'):return 'INVALID_TRANSITION'
            self.destroy()
        else:raise AssertionError("unvalidated event")
        self.sweep()
        if self.mode=='NORMAL' and not self.diagnostics():self.abort('INVARIANT_FAILURE')
        return 'OK'
    def run_tape(self,events,limit,recovery=False):
        rows=[]
        for i,e in enumerate(events[:limit]):
            if self.mode in TERMINAL:break
            if recovery:self.rp+=1
            else:self.ip+=1
            status=self.event(e)
            rows.append(dict(index=i,status=status,snapshot=self.snapshot()))
        return rows
    def epilogue(self,initial=True):
        if self.mode not in TERMINAL:
            if self.mode=='NORMAL':
                self.abort('EVENT_CAP' if self.ip==self.q['event_limit'] else 'EVENT_TAPE_EXHAUSTED')
            self.mode='FAILED_DRAINED' if self.fully_drained() else 'QUARANTINED'
            self.sweep()
        return self.snapshot()
    def run(self):
        initial=self.snapshot()
        events=self.run_tape(self.q['events'],self.q['event_limit'])
        epi=self.epilogue()
        ra='NOT_REQUESTED';re=[];repi=None;ru=0
        if 'recovery' in self.q:
            raw=self.q['recovery'];ru=len(raw) if type(raw) is list else None
            if self.mode!='QUARANTINED':ra='NOT_ELIGIBLE'
            else:
                try:tape(raw,self.n,16,True)
                except Invalid:ra='INVALID_REQUEST'
                else:
                    ra='ACCEPTED';re=self.run_tape(raw,16,True);ru=len(raw)-len(re);repi=self.epilogue(False)
        return dict(admission='ACCEPTED',initial=initial,events=events,epilogue=epi,recovery_admission=ra,recovery_events=re,recovery_epilogue=repi,final=self.snapshot(),initial_unprocessed=len(self.q['events'])-len(events),recovery_unprocessed=ru)

def x07(q):
    try:s=Scheduler(q)
    except Invalid:return reject(q,'INVALID_REQUEST')
    except GraphError:return reject(q,'INVALID_GRAPH')
    except CapacityError:return reject(q,'CAPACITY')
    return s.run()
