import hashlib,io,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from gpu_av1_cli import main,read_config,Prefix,SCHEMA,execute_scoped,scoped_service

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'manifest.json'
        self.c=dict(schema=SCHEMA,tuning_manifest={},family='BBB',frames=8,route='rolling-cpu',
                    assets={},graph_pins=None,filter_pin=None,gpu_filters=False)
    def write(self):
        b=json.dumps(self.c).encode();self.path.write_bytes(b);return hashlib.sha256(b).hexdigest()
    def test_manifest_identity(self):
        sha=self.write();self.assertEqual(read_config(self.path,sha),self.c)
        with self.assertRaisesRegex(ValueError,'manifest drift'):read_config(self.path,'0'*64)
        self.c['frames']=361
        with self.assertRaisesRegex(ValueError,'calibration scope'):read_config(self.path,self.write())
    def test_no_self_authorizing_encode(self):
        sha=self.write()
        with patch('gpu_av1_cli.preflight') as preflight:
            self.assertEqual(main(['encode','--manifest',str(self.path),'--manifest-sha256',sha,'--out','missing']),1)
            preflight.assert_not_called()
            with self.assertRaisesRegex(ValueError,'external task admission'):
                execute_scoped(self.c,'missing',authorize=lambda _:False)
            preflight.assert_not_called()
    def test_service_rejects_unbound_manifest(self):
        sha=self.write()
        with patch.dict('os.environ',{'R5_D01_SCOPED_MANIFEST_SHA256':'0'*64}):
            with self.assertRaisesRegex(ValueError,'owner service manifest binding'):
                scoped_service(self.path,sha,Path(self.tmp.name)/'out','missing')
    def test_prefix_does_not_consume_next_frame(self):
        from wide_gop import FRAME
        source=io.BytesIO(bytes(FRAME)+b'x');p=Prefix(source,1)
        self.assertEqual(len(p.read(FRAME)),FRAME);self.assertEqual(p.read(1),b'');self.assertEqual(source.read(),b'x')
        with self.assertRaisesRegex(ValueError,'truncated'):Prefix(io.BytesIO(b'x'),1).read(2)
    def test_inspect_is_nonexecuting(self):
        sha=self.write()
        with patch('gpu_av1_cli.preflight',return_value=(None,{}, {}, {})),patch('gpu_av1_cli.run') as run:
            self.assertEqual(main(['inspect','--manifest',str(self.path),'--manifest-sha256',sha]),0)
            run.assert_not_called()
if __name__=='__main__':unittest.main()
