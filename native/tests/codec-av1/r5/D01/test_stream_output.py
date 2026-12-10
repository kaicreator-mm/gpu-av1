import json, struct, subprocess, tempfile, unittest
from pathlib import Path
from stream_output import StreamOutput

class StreamTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory(); cls.root=Path(cls.tmp.name)
        p=cls.root/'input.ivf'; cls.w=64; cls.h=64; cls.n=12; cls.f=64*64*3//2
        subprocess.run(['ffmpeg','-nostdin','-v','error','-f','lavfi','-i','testsrc2=size=64x64:rate=30',
                        '-frames:v','12','-pix_fmt','yuv420p','-c:v','libaom-av1','-cpu-used','8','-usage','realtime',
                        '-g','4','-lag-in-frames','0','-f','ivf',str(p)],check=True,timeout=30)
        raw=subprocess.check_output(['ffmpeg','-v','error','-c:v','libdav1d','-i',str(p),'-f','rawvideo','-pix_fmt','yuv420p','-'],timeout=30)
        keys=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_packets','-show_entries','packet=pts,flags','-of','json',str(p)],timeout=30))['packets']
        b=p.read_bytes(); off=32; cls.rows=[]
        for i in range(cls.n):
            n,pts=struct.unpack_from('<IQ',b,off); assert pts==i; off+=12
            cls.rows.append((i,b[off:off+n],raw[i*cls.f:(i+1)*cls.f],'K' in keys[i]['flags'])); off+=n
        assert off==len(b) and len(raw)==cls.n*cls.f
    @classmethod
    def tearDownClass(cls): cls.tmp.cleanup()
    def sink(self,name): return StreamOutput(self.root/name,width=64,height=64,fps=30,frames=12)
    def test_real_stream(self):
        s=self.sink('ok')
        for row in self.rows: s.append_committed(*row)
        r=s.seal(timeout=30); self.assertTrue(r['dual_decoder_exact']); self.assertFalse(r['product_qualified']); self.assertEqual(r['frames'],12)
        self.assertEqual((s.out/'selected.ivf').read_bytes(),(self.root/'input.ivf').read_bytes())
        print('ACTUAL_IVF_SHA',r['ivf_sha256'],'RECON_SHA',r['recon_sha256'],'KEYS',r['keys'])
    def test_wrong_recon(self):
        s=self.sink('wrong')
        for i,p,r,k in self.rows: s.append_committed(i,p,(bytes([r[0]^1])+r[1:]) if i==5 else r,k)
        with self.assertRaisesRegex(ValueError,'reconstruction mismatch'): s.seal(timeout=30)
        self.assertTrue(s.failed); self.assertFalse((s.out/'selected.ivf').exists())
    def test_order(self):
        s=self.sink('order')
        with self.assertRaises(ValueError): s.append_committed(*self.rows[1])
        with self.assertRaises(ValueError): s.append_committed(*self.rows[0])
        self.assertFalse((s.out/'selected.ivf').exists())
    def test_partial(self):
        s=self.sink('partial'); s.append_committed(*self.rows[0])
        with self.assertRaisesRegex(ValueError,'complete stream'): s.seal(timeout=30)
        self.assertFalse((s.out/'selected.ivf').exists())
    def test_key_drift(self):
        s=self.sink('key')
        for i,p,r,k in self.rows: s.append_committed(i,p,r,not k if i==4 else k)
        with self.assertRaisesRegex(ValueError,'key flags'): s.seal(timeout=30)
        self.assertFalse((s.out/'selected.ivf').exists())
    def test_abort(self):
        s=self.sink('abort'); s.append_committed(*self.rows[0]); s.abort()
        with self.assertRaises(ValueError): s.seal(timeout=30)
        self.assertFalse((s.out/'selected.ivf').exists())
    def test_existing(self):
        s=self.sink('existing'); s.abort()
        with self.assertRaises(FileExistsError): self.sink('existing')
    def test_bound_evidence(self):
        s=StreamOutput(self.root/'bound',width=64,height=64,fps=30,frames=12,context={'route':'fixture'})
        for row in self.rows: s.append_committed(*row,evidence={'generation':row[0]//4+1})
        r=s.seal(timeout=30)
        self.assertEqual(r['context'],{'route':'fixture'})
        from stream_output import digest_file
        self.assertEqual(r['ledger_sha256'],digest_file(s.out/'frames.jsonl'))
        self.assertEqual(json.loads((s.out/'frames.jsonl').read_text().splitlines()[4])['evidence'],{'generation':2})
    def test_journal_drift(self):
        s=self.sink('tampered')
        for row in self.rows: s.append_committed(*row,evidence={'scope':'fixture'})
        s.ledger.flush()
        with (s.out/'frames.jsonl').open('ab') as f: f.write(b'corrupt')
        with self.assertRaisesRegex(ValueError,'journal drift'): s.seal(timeout=30)
        self.assertFalse((s.out/'selected.ivf').exists())
if __name__=='__main__': unittest.main()
