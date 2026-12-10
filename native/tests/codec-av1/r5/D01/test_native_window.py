"""Host owner/window tests; NativeCPU construction is a contract fixture."""
import ctypes
import os
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
import unittest
from native_window import NativeWindow

class Helper:
    def __init__(self):
        self.geometry=(640,384); self.qindex=208; self.max_frames=4
        self.calls=dict(native_batches=0,native_ac=0,dc=0,projections=0)
        self.hw_sse_calls=0; self.hw_sse_ns=0
        self.input=ctypes.create_string_buffer(64)
        self.output=ctypes.create_string_buffer(64)
    def compute(self,data):
        self.input.raw=data; self.output.raw=bytes(x^0x55 for x in self.input.raw)
        self.calls['dc']+=1; self.hw_sse_calls+=1
        return self.output.raw

class NativeWindowTest(unittest.TestCase):
    def make(self,frames=5,window=2,factory=Helper):
        s=NativeWindow(factory,frames=frames,window=window,geometry=(640,384),qindex=208)
        self.addCleanup(s.abort);return s
    def test_same_work_and_constructor_counts(self):
        results=[]
        for window in (1,2,4):
            s=self.make(window=window); out=[]; instances=[]; counters=[]
            for i in range(5):
                n=s.acquire(i);instances.append(n);counters.append(n.calls)
                self.assertEqual(sum(n.calls.values()),0);self.assertEqual(n.hw_sse_calls,0)
                out.append(n.compute(bytes([i])*64));s.complete(i,n)
            report=s.finish();expected=(5+window-1)//window
            self.assertEqual((report['instances'],report['reuses']),(expected,5-expected))
            self.assertEqual(len({id(n) for n in instances}),expected)
            self.assertEqual([c['dc'] for c in counters],[1]*5)
            results.append(out)
        self.assertEqual(results[0],results[1]);self.assertEqual(results[1],results[2])
    def test_order(self):
        s=self.make();n=s.acquire(0)
        with self.assertRaisesRegex(ValueError,'admission'):s.acquire(1)
        self.assertTrue(s.failed);self.assertIsNone(s.native)
        with self.assertRaises(ValueError):s.complete(0,n)
    def test_wrong_instance(self):
        s=self.make();s.acquire(0)
        with self.assertRaisesRegex(ValueError,'completion'):s.complete(0,Helper())
        self.assertTrue(s.failed)
    def test_quantizer_drift(self):
        s=self.make();n=s.acquire(0);n.qindex=192
        with self.assertRaisesRegex(ValueError,'profile drift'):s.complete(0,n)
    def test_environment_drift(self):
        s=self.make();n=s.acquire(0);s.complete(0,n)
        with patch.dict(os.environ,{'GPU_AV1_HW_MODE':'different'}):
            with self.assertRaisesRegex(ValueError,'configuration drift'):s.acquire(1)
    def test_wrong_thread(self):
        s=self.make()
        with ThreadPoolExecutor(max_workers=1) as p:
            with self.assertRaisesRegex(ValueError,'owner'):p.submit(s.acquire,0).result()
        self.assertTrue(s.failed)
    def test_factory_failure(self):
        def fail():raise RuntimeError('native initialization')
        s=self.make(factory=fail)
        with self.assertRaisesRegex(RuntimeError,'initialization'):s.acquire(0)
        self.assertTrue(s.failed);self.assertEqual(s.created,0)
    def test_incomplete(self):
        s=self.make();n=s.acquire(0);s.complete(0,n)
        with self.assertRaisesRegex(ValueError,'incomplete'):s.finish()
        self.assertTrue(s.failed);self.assertIsNone(s.native)

if __name__=='__main__':unittest.main()
