import ctypes as C, hashlib, io, os, subprocess, tempfile, unittest
from pathlib import Path
from wide_stream_abi import Config, ENCODE, P, View, encode_stream, execute_native
from wide_gop import FRAME, packets
import test_wide_gop

class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();cls.root=Path(cls.tmp.name)
        source=Path(os.environ['R5_WIDE_ABI_SOURCE'])
        cls.lib=cls.root/'libwide.so'
        subprocess.run(['g++','-std=c++20','-O2','-Wall','-Wextra','-Wpedantic','-Werror','-shared','-fPIC',str(source),'-o',str(cls.lib)],check=True)
        cls.sha=hashlib.sha256(cls.lib.read_bytes()).hexdigest()
        test_wide_gop.WideTests.setUpClass();cls.raw=test_wide_gop.WideTests.raw;cls.ivf=test_wide_gop.WideTests.ivf
    @classmethod
    def tearDownClass(cls):
        test_wide_gop.WideTests.tearDownClass();cls.tmp.cleanup()
    def fixture(self,raw,n):
        self.assertEqual((raw,n),(self.raw,4))
        rows=[dict(index=i,key=i==0,recon_sha256=hashlib.sha256(raw[i*FRAME:(i+1)*FRAME]).hexdigest()) for i in range(n)]
        return self.ivf,raw,dict(frames=rows),dict(device=None)
    def call(self,provider=None,authorize=lambda:True):
        out=[]
        result=encode_stream(library=self.lib,sha256=self.sha,source=io.BytesIO(self.raw*2),frames=8,encode=provider or self.fixture,pad=lambda x:x,
            options=dict(graph_pins=None,filter_pin=None,gpu_filters=False),authorize=authorize,on_packet=lambda *args:out.append(args))
        return result,out
    def test_actual_av1_packet_fixture(self):
        r,out=self.call();self.assertEqual(r['frames'],8)
        self.assertEqual([v[0] for v in out],packets(self.ivf,4)*2)
        self.assertEqual([v[1] for v in out],list(range(8)));self.assertEqual([v[1] for v in out if v[2]],[0,4])
    def test_authority_and_provider_failure(self):
        with self.assertRaisesRegex(ValueError,'external task admission'):self.call(authorize=lambda:False)
        def bad(raw,n):
            ivf,recon,ledger,metrics=self.fixture(raw,n);ledger['frames'][3]['recon_sha256']='0'*64
            return ivf,recon,ledger,metrics
        with self.assertRaisesRegex(ValueError,'reconstruction proof'):self.call(bad)
    def test_native_authority_before_assets(self):
        with self.assertRaisesRegex(ValueError,'external task admission'):
            execute_native(library='missing',sha256='0'*64,source='missing',source_sha256='0'*64,frames=8,assets={},route='rolling-cpu',authorize=lambda scope:False,on_packet=lambda *_:None)
    def test_native_backpressure_and_atomic_failure(self):
        l=C.CDLL(str(self.lib))
        def bind(name,args):
            f=getattr(l,'r5_wide_'+name);f.argtypes=args;f.restype=C.c_int;return f
        create=bind('stream_create',[C.POINTER(Config),C.POINTER(P)])
        submit=bind('stream_submit',[P,P,C.c_size_t,C.c_int64])
        receive=bind('stream_receive',[P,C.POINTER(P)]);flush=bind('stream_flush',[P])
        l.r5_wide_stream_destroy.argtypes=[P];l.r5_wide_stream_destroy.restype=None
        l.r5_wide_packet_destroy.argtypes=[P];l.r5_wide_packet_destroy.restype=None
        calls=[]
        @ENCODE
        def cb(_,data,length,n,first,emit,ctx):
            calls.append((n,first))
            b=C.create_string_buffer(b'x')
            for i in range(n):
                if emit(ctx,b,1,i,int(i==0)):return 6
            return 6 if first else 0
        cfg=Config(C.sizeof(Config),9,cb,None);s=P();self.assertEqual(create(C.byref(cfg),C.byref(s)),0)
        try:
            b=C.create_string_buffer(FRAME);p=P()
            self.assertEqual(flush(s),1)
            for i in range(4):self.assertEqual(submit(s,b,FRAME,i),0)
            self.assertEqual(submit(s,b,FRAME,4),4)
            for i in range(4):
                p=P();self.assertEqual(receive(s,C.byref(p)),0);l.r5_wide_packet_destroy(p)
            p=P();self.assertEqual(receive(s,C.byref(p)),4)
            for i in (4,5):self.assertEqual(submit(s,b,FRAME,i),0)
            self.assertEqual(submit(s,b,FRAME,6),6)
            self.assertEqual(receive(s,C.byref(p)),6);self.assertFalse(p.value)
            self.assertEqual(flush(s),6);self.assertEqual(calls,[(4,0),(3,4)])
        finally:l.r5_wide_stream_destroy(s)

if __name__=='__main__':unittest.main()
