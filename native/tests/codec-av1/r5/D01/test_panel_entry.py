import json, subprocess, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from schedule_portfolio import inventory,digest
from schedule_panel import plan_panel
from panel_entry import checkout,preflight,execute,route_assets
from stream_output import digest_file

class EntryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve()
        self.repo=self.root/'repo';self.repo.mkdir();self.git('init','-q');self.git('config','user.email','test@example.invalid');self.git('config','user.name','Test');(self.repo/'README').write_text('fixture');(self.repo/'.gitignore').write_text('*.pyc\n');self.git('add','.');self.git('commit','-qm','fixture');self.head=self.git('rev-parse','HEAD')
        self.source=self.root/'tuning.yuv';self.source.write_bytes(bytes(737280));self.build=self.root/'build';self.build.mkdir();(self.build/'native.so').write_bytes(b'fixture native')
        self.assets={'cpu':{'native':digest_file(self.build/'native.so'),'graph':None}}
        scope=dict(head=self.head,protocol='a'*64,source=digest_file(self.source),frames=2,purpose='calibration',assets=digest(self.assets));self.m=inventory(scope=scope,graph_cpu=False,sm70=False,coexistence=False,host_prefetch=False);self.p=plan_panel(self.m)
        self.mf=self.root/'manifest.json';self.mf.write_text(json.dumps(self.m));self.af=self.root/'assets.json';self.af.write_text(json.dumps(self.assets));self.paths=dict(repo=self.repo,source=self.source,build=self.build,assets=None,control=None,filter_cubin=None,region_session=None,resident_window=None,manifest_file=self.mf,assets_file=self.af)
    def git(self,*args):return subprocess.check_output(['git','-C',str(self.repo),*args],text=True).strip()
    def test_actual_preflight_no_dispatch(self):
        r=preflight(self.m,self.p,**self.paths);self.assertEqual(r['attempts'],3);self.assertFalse(r['formal_authority']);self.assertEqual(r['assets'],self.assets)
    def test_checkout_drift(self):
        (self.repo/'unexpected.py').touch()
        with self.assertRaisesRegex(ValueError,'checkout drift'):checkout(self.repo,self.head)
        (self.repo/'unexpected.py').unlink();(self.repo/'shadow.pyc').touch()
        with self.assertRaisesRegex(ValueError,'ignored checkout files'):checkout(self.repo,self.head)
    def test_native_drift(self):
        (self.build/'native.so').write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'route asset drift'):preflight(self.m,self.p,**self.paths)
    def test_source_drift(self):
        self.source.write_bytes(bytes([1])*737280)
        with self.assertRaisesRegex(ValueError,'source drift'):preflight(self.m,self.p,**self.paths)
    def test_external_authority_refusal(self):
        def refuse(*_):raise RuntimeError('B00 not accepted')
        with patch('panel_entry.PanelHost') as h:
            with self.assertRaisesRegex(RuntimeError,'B00 not accepted'):execute(self.m,self.p,root=self.root/'out',witness=self.root/'unused',timeout=60,authorize=refuse,**self.paths)
            h.assert_not_called()
            with self.assertRaisesRegex(ValueError,'admission refused'):execute(self.m,self.p,root=self.root/'out',witness=self.root/'unused',timeout=60,authorize=lambda *_:False,**self.paths)
            h.assert_not_called()
if __name__=='__main__':unittest.main()
