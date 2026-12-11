import ctypes as C
import unittest
from expanded_serial_wave import SerialWave32
from expanded_wave import MAX_OUT
from wide_reference import FRAME
class MockDevice:
    def __init__(self):
        self.closed=False;self.streams=[];self.launches=0;self.node_executions=0;self.events=[]
    def transfer_bound(self,p,n):self.events.append(('bound',n))
    def guard_scratch(self,s,e):self.events.append(('scratch',s,e))
    def upload(self,p,b):self.events.append(('upload',b))
    def memset(self,p,v,n):self.events.append(('memset',v,n))
    def launch(self,*a):self.events.append(('launch',a[1],a[4],a[8]))
    def download(self,p,n):self.events.append(('download',n));return b'X'*n
class Serial(unittest.TestCase):
    def setup_wave(self):
        w=SerialWave32.__new__(SerialWave32);w.d=MockDevice();w.ps=[object(),object(),object()];w.kernel=object();w.in_cap=100
        w.launch_profiles={1:(7,[w.ps[0],w.ps[1],C.c_uint(1),w.ps[2]],object())}
        w.serial=dict(transactions=0,removed_explicit_syncs=0,transfer_ns=0)
        return w
    def test_transaction(self):
        w=self.setup_wave();self.assertEqual(w.transfer(b'abc',12,1),b'X'*12)
        self.assertEqual([a[0] for a in w.d.events],['bound','scratch','upload','memset','launch','download'])
        self.assertEqual(w.d.launches,1);self.assertEqual(w.serial['removed_explicit_syncs'],1)
    def test_guards(self):
        for field,value in (('closed',True),('streams',[1])):
            w=self.setup_wave();setattr(w.d,field,value)
            with self.assertRaises(ValueError):w.transfer(b'abc',12,1)
            self.assertEqual(w.d.events,[])
        w=self.setup_wave()
        with self.assertRaises(ValueError):w.transfer(b'abc',MAX_OUT+1,1)
        w.launch_profiles[1][1][2].value=2
        with self.assertRaises(ValueError):w.transfer(b'abc',12,1)
        self.assertEqual(w.d.events,[])
