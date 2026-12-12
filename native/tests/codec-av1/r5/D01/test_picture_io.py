import io
import threading
import unittest
from picture_io import PictureIO
import test_stream_output as fixture


class Sink:
    def __init__(self):self.rows=[]
    def append_committed(self,i,p,r,k,*,evidence=None):self.rows.append((i,p,r,k,evidence))


class PictureIOTest(unittest.TestCase):
    def test_serial_and_parallel_real_stream(self):
        fixture.StreamTest.setUpClass()
        try:
            f=fixture.StreamTest; reports=[]
            for window in (1,2):
                sink=f.sink(f,'io'+str(window))
                raw=b''.join(row[2] for row in f.rows)
                with io.BytesIO(raw) as source, PictureIO(source,sink,frames=f.n,frame_bytes=f.f,window=window) as p:
                    current=p.take(); future=p.take()
                    for i,packet,recon,key in f.rows:
                        self.assertEqual(current,recon);p.drain_output()
                        p.append_committed(i,packet,recon,key,evidence={'source_index':i})
                        current=future;future=p.take() if i+1<f.n else b''
                    self.assertEqual((current,future),(b'',b''));m=p.finish()
                    self.assertEqual((m['source_pictures'],m['output_pictures']),(f.n,f.n))
                    self.assertEqual((m['prefetch_slots_peak'],m['output_slots_peak']),(window-1,window-1))
                r=sink.seal(timeout=30);reports.append(r)
                self.assertEqual((sink.out/'selected.ivf').read_bytes(),(f.root/'input.ivf').read_bytes())
            self.assertEqual(reports[0],reports[1])
            print('IO_REAL_STREAM',reports[0]['ivf_sha256'],reports[0]['recon_sha256'])
        finally:fixture.StreamTest.tearDownClass()

    def test_actual_independent_workers(self):
        read_started=threading.Event(); write_started=threading.Event(); release=threading.Event(); ids=[]
        class Source(io.BytesIO):
            def read(self,n):
                ids.append(('read',threading.get_ident()))
                if self.tell()==4:
                    read_started.set()
                    if not release.wait(3):raise RuntimeError('test reader timeout')
                return super().read(n)
        class Output(Sink):
            def append_committed(self,*a,**kw):
                ids.append(('write',threading.get_ident()));write_started.set()
                if not release.wait(3):raise RuntimeError('test writer timeout')
                super().append_committed(*a,**kw)
        sink=Output();p=PictureIO(Source(b'abcdefgh'),sink,frames=2,frame_bytes=4,window=2)
        try:
            self.assertEqual(p.take(),b'abcd');self.assertTrue(read_started.wait(2))
            p.append_committed(0,b'p',b'abcd',True)
            self.assertTrue(write_started.wait(2))
            self.assertEqual(len({tid for _,tid in ids}),2)
            self.assertNotIn(threading.get_ident(),{tid for _,tid in ids})
        finally:release.set()
        try:
            p.drain_output();self.assertEqual(p.take(),b'efgh');self.assertEqual(p.take(),b'')
            p.append_committed(1,b'q',b'efgh',False);p.finish();self.assertEqual(len(sink.rows),2)
        finally:p.close()

    def test_short_source(self):
        for window in (1,2):
            with PictureIO(io.BytesIO(b'abc'),Sink(),frames=1,frame_bytes=4,window=window) as p:
                with self.assertRaisesRegex(ValueError,'truncated picture'):p.take()
                self.assertTrue(p.failed)

    def test_trailing_source(self):
        with PictureIO(io.BytesIO(b'abcde'),Sink(),frames=1,frame_bytes=4,window=2) as p:
            self.assertEqual(p.take(),b'abcd')
            with self.assertRaisesRegex(ValueError,'trailing bytes'):p.take()

    def test_write_failure_before_next_commit(self):
        class Broken(Sink):
            def append_committed(self,*a,**kw):raise OSError('disk failure')
        with PictureIO(io.BytesIO(b'abcdefgh'),Broken(),frames=2,frame_bytes=4,window=2) as p:
            p.append_committed(0,b'p',b'abcd',True)
            with self.assertRaisesRegex(OSError,'disk failure'):p.drain_output()
            with self.assertRaisesRegex(ValueError,'ordered output'):p.append_committed(1,b'q',b'efgh',False)

    def test_pending_slot_bound(self):
        with PictureIO(io.BytesIO(b'abcdefgh'),Sink(),frames=2,frame_bytes=4,window=2) as p:
            p.append_committed(0,b'p',b'abcd',True)
            with self.assertRaisesRegex(ValueError,'undrained'):p.append_committed(1,b'q',b'efgh',False)

    def test_evidence_snapshot(self):
        started=threading.Event();release=threading.Event()
        class Delayed(Sink):
            def append_committed(self,*a,**kw):
                started.set()
                if not release.wait(3):raise RuntimeError('test timeout')
                super().append_committed(*a,**kw)
        sink=Delayed()
        with PictureIO(io.BytesIO(b'abcd'),sink,frames=1,frame_bytes=4,window=2) as p:
            e={'slots':[0]};p.append_committed(0,b'p',b'abcd',True,evidence=e)
            try:self.assertTrue(started.wait(2));e['slots'][0]=99
            finally:release.set()
            p.drain_output();self.assertEqual(sink.rows[0][-1],{'slots':[0]})

    def test_incomplete_finish(self):
        with PictureIO(io.BytesIO(b'abcd'),Sink(),frames=1,frame_bytes=4,window=2) as p:
            self.assertEqual(p.take(),b'abcd');self.assertEqual(p.take(),b'')
            with self.assertRaisesRegex(ValueError,'incomplete'):p.finish()

if __name__=='__main__':unittest.main()
