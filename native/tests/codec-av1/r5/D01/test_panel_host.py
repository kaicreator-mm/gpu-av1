import copy
import fcntl
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from panel_host import PanelHost,check_limits,stable_limits,exclusive,child,GIB,load_witness

class HostTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.p=Path(self.tmp.name)
        self.limits=dict(path='/x.service',memory_max=12*GIB,memory_peak=1,swap_max=0,swap_current=0,pids_max=128,affinity=[0],events=dict(max=0,oom=0,oom_kill=0))
    def test_limits_and_drift(self):
        check_limits(self.limits);stable_limits(self.limits,self.limits)
        for k,v in [('memory_max',8*GIB),('swap_current',1),('affinity',[0,1]),('pids_max',129),('events',dict(max=0,oom=1,oom_kill=0))]:
            bad=dict(self.limits,**{k:v})
            with self.assertRaises(ValueError):check_limits(bad)
        with self.assertRaisesRegex(ValueError,'envelope drift'):stable_limits(self.limits,dict(self.limits,path='/y.service'))
    def test_real_exclusive_and_release(self):
        a,b=[self.p/x for x in ('shared','project')]
        a.touch();b.touch()
        with exclusive(a,b):
            with self.assertRaises(BlockingIOError):
                with exclusive(a,b):self.fail('double lock')
        with exclusive(a,b):pass
        with b.open('r+') as f:
            fcntl.flock(f,fcntl.LOCK_EX)
            with self.assertRaises(BlockingIOError):
                with exclusive(a,b):self.fail('project busy')
            with a.open('r+') as g:fcntl.flock(g,fcntl.LOCK_EX|fcntl.LOCK_NB)
    def test_real_child_exit_and_timeout(self):
        with (self.p/'child.log').open('wb') as f:
            self.assertEqual(child([sys.executable,'-c','print(123)'],f,3),0)
            with self.assertRaises(subprocess.TimeoutExpired):child([sys.executable,'-c','import time;time.sleep(10)'],f,0.1)
        self.assertIn(b'123',(self.p/'child.log').read_bytes())
    def test_pinned_witness_rejects_drift(self):
        f=self.p/'witness.py';f.write_text('raise RuntimeError("must not execute")')
        with self.assertRaisesRegex(ValueError,'witness drift'):load_witness(f)
    def host(self):
        w=SimpleNamespace(snapshot=lambda:{'actual':True},admit_host=lambda *a,**kw:None,verify_window=lambda *a,**kw:{'swap_in_pages':1,'swap_out_pages':0})
        h=PanelHost(w,timeout=3);h.active=True;return h
    def test_resource_receipt_and_admission_consumption(self):
        h=self.host()
        with patch('panel_host.cgroup',return_value=self.limits),patch('panel_host.gpu_idle'):
            h.admit({'attempt_id':'test'})
            with (self.p/'a.log').open('xb') as f:self.assertEqual(h.invoke([sys.executable,'-c','print(1)'],f),0)
            r=json.loads((self.p/'a.resource.json').read_text());self.assertEqual(r['status'],'SCOPED_RESOURCE_PASS');self.assertFalse(r['formal_authority']);self.assertGreaterEqual(len(r['samples']),2)
            with self.assertRaisesRegex(ValueError,'invocation admission'):h.invoke([],None)
    def test_failure_receipt_and_latch(self):
        h=self.host()
        with patch('panel_host.cgroup',return_value=self.limits),patch('panel_host.gpu_idle'):
            h.admit({'attempt_id':'test'})
            with (self.p/'b.log').open('xb') as f:
                with self.assertRaisesRegex(ValueError,'child failed'):h.invoke([sys.executable,'-c','raise SystemExit(3)'],f)
            r=json.loads((self.p/'b.resource.json').read_text());self.assertEqual((r['status'],r['exit_code']),('HOLD',3));self.assertTrue(h.failed)
            with self.assertRaisesRegex(ValueError,'ownership'):h.admit({})

if __name__=='__main__':unittest.main()
