"""Bounded same-leaf multi-motion resident numeric wave contract."""
import struct
from pathlib import Path
from types import SimpleNamespace
from resource_contract import Layout,ScoreVariant,need
from candidate_frontier import Ticket,validate_wave
from wide_quantizer import private_module
MAX_GROUPS=9
MAX_AC=18
MOTION=ScoreVariant('cuda.sm70.resident_motion_wave','adaptive_resident',
    Layout('resident-motion-sparse16-v1',24*MAX_AC+MAX_GROUPS*(8+128+4096),MAX_AC*(12+4096),MAX_GROUPS,MAX_AC),
    64,('sm70',),'host_candidate',residency='frame_source_device_prediction_host')

def prepare(requests,scan,validate,resident):
    need(type(requests) is tuple and 1<=len(requests)<=MAX_GROUPS,'motion wave group bound')
    first=requests[0];root=(first.frame,first.x,first.y,first.qindex,first.reference_epoch)
    trials=[];regions={};seen=set();last=-1;count=0
    for r in requests:
        need((r.frame,r.x,r.y,r.qindex,r.reference_epoch)==root and not r.child,'motion wave same leaf/epoch')
        t=r.trial
        need(type(t) is tuple and len(t)==3 and t[0] in (32,64) and type(t[1]) is tuple and len(t[1])==2 and all(type(x) is int for x in t[1]) and type(t[2]) is int and 0<=t[2]<3,'motion trial identity')
        need(t[0]==first.trial[0] and r.size==(t[0] if r.plane==0 else t[0]//2),'motion trial size')
        need(r.reference_epoch>=0 or (t[1]==(0,0) and t[2]==0),'key trial scope')
        need((t[2],r.plane) not in seen and t[2]>=last,'motion trial order/duplicate')
        if t[2]!=last:
            trials.append([]);last=t[2]
        elif trials[-1]:
            need(t==trials[-1][0].trial and r.plane>trials[-1][-1].plane,'motion trial plane order')
        seen.add((t[2],r.plane));trials[-1].append(r)
        if r.plane not in regions:regions[r.plane]=(resident.region(r),r.src,r.ordinal)
        else:need((r.src,r.ordinal)==regions[r.plane][1:],'motion trial source/ordinal drift')
    need(len(trials)<=3,'motion trial count')
    for wave in trials:count+=validate_wave(tuple(wave),scan,validate)
    need(1<=count<=MAX_AC,'motion wave candidate bound')
    header=bytearray();payload=bytearray();tickets=[];out=0
    for r in requests:
        off,stride=regions[r.plane][0];positions=scan(r.size)
        group_offset=24*count+len(payload)
        payload.extend(struct.pack('<'+'i'*(2+16*len(r.vectors)),r.size,r.qindex,*(v[i] for v in r.vectors for i in positions)))
        payload.extend(r.pred)
        for local in range(len(r.vectors)):
            header.extend(struct.pack('<6I',group_offset,local,len(r.vectors),out,off,stride))
            tickets.append(Ticket(r,local,out));out+=12+r.size*r.size
    raw=bytes(header+payload)
    need(len(tickets)==count and len(raw)<=MOTION.layout.max_input and out<=MOTION.layout.max_output,'motion resident layout')
    return raw,out,tuple(tickets)

def scheduler_type():
    here=Path(__file__).resolve().parent
    p=next((d/'research/g06g/native/score_scheduler.py' for d in (here,*here.parents) if (d/'research/g06g/native/score_scheduler.py').is_file()),None)
    need(p is not None,'motion scheduler source missing')
    m=private_module(SimpleNamespace(__file__=str(p)),'d01_motion_score_scheduler')
    need('motion_prepare' in m.ScoreWave.__init__.__code__.co_varnames,'motion scheduler capability')
    return m.ScoreWave
