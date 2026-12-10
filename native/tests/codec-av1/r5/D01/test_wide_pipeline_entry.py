import hashlib,io,tempfile,unittest
from pathlib import Path
from wide_pipeline_entry import ExactInput,raw_input,execute
from wide_gop import FRAME

class Chunks(io.BytesIO):
    def read(self,n):return super().read(min(n,3))
class Tests(unittest.TestCase):
    def test_exact_pipe_chunks_and_terminal(self):
        done=[];s=ExactInput(Chunks(b'abcdefgh'),lambda:done.append(True));self.assertEqual(s.read(8),b'abcdefgh');self.assertEqual(done,[]);self.assertEqual(s.read(1),b'');self.assertEqual(done,[True])
        with self.assertRaisesRegex(ValueError,'read extent'):s.read(1)
    def test_decoder_failure_not_eof(self):
        def fail():raise RuntimeError('decoder failed')
        with self.assertRaisesRegex(RuntimeError,'decoder failed'):ExactInput(io.BytesIO(b''),fail).read(1)
    def test_raw_input_pins(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'raw';data=bytes(2*FRAME);p.write_bytes(data);sha=hashlib.sha256(data).hexdigest()
            with raw_input(p,2,sha) as s:self.assertEqual(s.read(2*FRAME),data);self.assertEqual(s.read(1),b'')
            with self.assertRaisesRegex(ValueError,'input pin'):
                with raw_input(p,2,'a'*64):pass
    def test_authority_before_provider_import(self):
        with self.assertRaisesRegex(ValueError,'external task admission'):execute(source='not-present',out='not-present',frames=8,source_sha256='a'*64,normalized_sha256='a'*64,source_mode='raw',plan={},assets={},context={},authorize=lambda *_:False)
if __name__=='__main__':unittest.main()
