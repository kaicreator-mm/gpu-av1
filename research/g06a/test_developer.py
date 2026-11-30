"""Open developer tests; not independent held-out fixtures."""
import json, random, unittest, subprocess, sys
from pathlib import Path
from primitives import x01,x03
from scheduler import x07

R=random.Random(601)
def base_state():
    return dict(R=[R.randrange(256) for _ in range(4)],S=[R.randrange(16) for _ in range(4)],P=[R.randrange(33) for _ in range(4)],C=R.randrange(65536),N=R.randrange(65536),version=R.randrange(1,1000))
def semantic(r):
    return {**r,'candidates':[{k:v for k,v in c.items() if k not in ('logical_bytes_copied','materializations')} for c in r['candidates']]}
def frame(i,mask,reads=(),deps=()):
    return dict(generation=1,reads=list(reads),extra_deps=list(deps),refresh_mask=mask)
def ev(k,i=None):
    return dict(kind=k,generation=1,**({} if i is None else dict(frame=i,epoch=i+1)))
def plan(plans,events,**kw):
    return dict(generation=1,plans=plans,events=events,frame_pool=8,max_reader_leases=32,max_output_leases=8,max_active_work=2,max_completed_pending=8,event_limit=128,tick_limit=4,drain_tick_limit=2,**kw)
def done(i):
    return [ev(k,i) for k in ('SOURCE','START','PIXELS','METADATA','PAYLOAD','WORK_DONE','PUBLISH','EMIT','RELEASE_OUTPUT')]

class DeveloperTests(unittest.TestCase):
    def test_rank_permutation(self):
        for _ in range(200):
            src=dict(w=4,h=1,samples=[R.randrange(256) for _ in range(4)])
            c=[dict(w=4,h=1,samples=[R.randrange(256) for _ in range(4)],key=[0,0,R.randrange(6)]) for _ in range(12)]
            c+=c[:3]
            q=dict(metric=R.choice(['SAD','SSD']),source=src,candidates=c,K=R.randrange(1,17),attempt_limit=R.randrange(16),fallback_key=[0,0,R.randrange(8)])
            a=x01(q); R.shuffle(c); self.assertEqual(a,x01(q))
            self.assertEqual(a['attempted'],a['evaluated']+a['rejected']+a['duplicates'])
            self.assertEqual(a['attempted']+a['unprocessed'],len(c))
            self.assertLessEqual(a['attempted'],q['attempt_limit'])
            self.assertEqual(a['ranking'],sorted(a['ranking'],key=lambda t:(t['cost'],t['key'])))
    def test_transactions(self):
        for _ in range(240):
            b=base_state()
            cs=[dict(id=i,steps=[dict(i=R.randrange(4),j=R.randrange(4),delta=R.randrange(-30,31),mode=R.randrange(16),symbol=R.randrange(4),target=R.randrange(256)) for _ in range(R.randrange(1,9))]) for i in range(R.randrange(1,9))]
            q=dict(base=b,live=b,cancel=R.choice([False,False,True]),candidates=cs,step_limit=R.randrange(65),representation='FULL',overlay_limit=14)
            full=x03(q)
            for cap in (0,1,4,14):
                o=x03({**q,'representation':'OVERLAY','overlay_limit':cap})
                self.assertEqual(semantic(full),semantic(o))
                self.assertTrue(all(c['materializations']<=1 and c['logical_bytes_copied']==56*c['materializations'] for c in o['candidates']))
            self.assertEqual(full['steps_reserved'],full['steps_executed']+full['steps_unused_reserved'])
            self.assertLessEqual(full['steps_reserved'],q['step_limit'])
            self.assertEqual(full['publication_count'],int(full['outcome']=='PUBLISHED'))
            if not full['publication_count']:self.assertEqual(full['public_state'],b)
    def test_scheduler_invariants(self):
        for _ in range(160):
            ps=[frame(0,3),frame(1,1),frame(2,2,[1])]
            events=[]
            for i in range(3):events.extend(done(i))
            events.append(ev('CLOSE'))
            if R.randrange(2):R.shuffle(events)
            q=plan(ps,events)
            a=x07(q)
            self.assertEqual(a['admission'],'ACCEPTED')
            prev=None
            for s in [a['initial']]+[e['snapshot'] for e in a['events']]+[a['epilogue']]:
                self.assertEqual(s['ordered_output'],list(range(s['next_emit'])))
                self.assertEqual(s['active_count'],sum(f['work']=='OUTSTANDING' for f in s['frames']))
                for f in s['frames']:
                    self.assertEqual(f['alias_count'],s['slots'].count(f['id']))
                    self.assertEqual(f['reader_count'],sum(f['id'] in g['held_reads'] for g in s['frames']))
                    if f['retired']:
                        self.assertFalse(f['alias_count'] or f['reader_count'] or f['output']!='NONE' or f['completed_pending']!='NONE' or f['work']=='OUTSTANDING')
                if prev:
                    self.assertTrue(set(prev['retired'])<=set(s['retired']))
                    if prev['abort_reason']:
                        self.assertEqual(prev['abort_reason'],s['abort_reason'])
                        self.assertEqual(prev['ordered_output'],s['ordered_output'])
                prev=s
    def test_parser_rejects(self):
        candidate=Path(__file__).with_name('candidate.py')
        for exp in ('X01-A','X03-A','X07-A'):
            cap=65536 if exp=='X07-A' else 2*1024*1024
            depth=12 if exp=='X07-A' else 16
            for raw in (b'{"a":1,"a":2}',b'{"a":1.0}',b'{"a":NaN}',b'\xff',b'['*(depth+1)+b'0'+b']'*(depth+1),b' '*(cap+1)):
                p=subprocess.run([sys.executable,'-B',str(candidate),exp],input=raw,capture_output=True,timeout=5,check=True)
                result=json.loads(p.stdout);self.assertEqual(result['admission' if exp=='X07-A' else 'outcome'],'INVALID_REQUEST')

if __name__=='__main__':unittest.main(verbosity=2)
