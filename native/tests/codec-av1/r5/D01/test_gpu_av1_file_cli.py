import hashlib, json, tempfile, unittest, subprocess, shutil, os
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch
from gpu_av1_cli import FILE_SCHEMA, read_config, preflight, execute_scoped, scoped_service
from schedule_portfolio import digest
from wide_pipeline_entry import demux_input
from wide_gop import FRAME

class FileTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.raw=self.root/'input.yuv'
        with self.raw.open('wb') as f:f.truncate(8*FRAME)
        sha=hashlib.sha256(self.raw.read_bytes()).hexdigest()
        self.c=dict(schema=FILE_SCHEMA,source=str(self.raw),source_mode='raw',source_sha256=sha,
                    normalized_sha256=sha,provenance='synthetic',frames=8,route='rolling-cpu',
                    assets={},graph_pins=None,filter_pin=None,gpu_filters=False)
        self.manifest=self.root/'config.json'
    def write(self):
        b=json.dumps(self.c).encode();self.manifest.write_bytes(b);return hashlib.sha256(b).hexdigest()
    def test_file_manifest_and_preflight(self):
        c=read_config(self.manifest,self.write())
        with patch('gpu_av1_cli.pin_files',return_value={}):
            source,lineage,plan,strategy=preflight(c)
            self.assertEqual(source,self.raw);self.assertEqual(plan['placements'],[0,0])
            self.assertEqual(lineage['source_sha256'],c['source_sha256'])
            with self.raw.open('r+b') as f:f.write(b'x')
            with self.assertRaisesRegex(ValueError,'source drift'):preflight(c)
    def test_holdout_or_wrong_hash_not_admitted(self):
        self.c['provenance']='holdout'
        with self.assertRaisesRegex(ValueError,'file manifest scope'):read_config(self.manifest,self.write())
        self.c['provenance']='synthetic';self.c['normalized_sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'raw input identity'):read_config(self.manifest,self.write())
    def test_execute_dispatches_existing_file_pipeline(self):
        c=read_config(self.manifest,self.write())
        with patch('gpu_av1_cli.pin_files',return_value={}),patch('os.sched_getaffinity',return_value={0}),patch.dict('os.environ',{'OMP_NUM_THREADS':'1'}),patch('wide_pipeline_entry.execute',return_value={'ok':True}) as run:
            r=execute_scoped(c,self.root/'result',authorize=lambda _:True)
            self.assertTrue(r['ok']);kw=run.call_args.kwargs
            self.assertEqual(kw['source'],self.raw);self.assertEqual(kw['source_mode'],'raw')
            self.assertTrue(kw['authorize'](kw['plan'],kw['context']))
    def test_service_input_mismatch_fails_before_dispatch(self):
        sha=self.write()
        with patch.dict('os.environ',{'R5_D01_SCOPED_MANIFEST_SHA256':sha}),patch('gpu_av1_cli.pin_files',return_value={}),patch('panel_host.PanelHost') as host:
            with self.assertRaisesRegex(ValueError,'input path must match'):
                scoped_service(self.manifest,sha,self.root/'out.ivf','unused',input_path=self.root/'wrong')
            host.assert_not_called()
    def test_real_container_demux_exact(self):
        ffmpeg=shutil.which('ffmpeg')
        self.assertTrue(ffmpeg)
        src=self.root/'input.mkv'
        subprocess.run([ffmpeg,'-nostdin','-v','error','-f','lavfi','-i','color=c=blue:s=1920x1080:r=30','-frames:v','8','-c:v','ffv1','-threads','1',str(src)],check=True,timeout=30)
        sha=hashlib.sha256(src.read_bytes()).hexdigest()
        h=hashlib.sha256()
        with demux_input(src,sha,ffmpeg,self.root/'demux.log') as f:
            for _ in range(8):
                raw=f.read(FRAME);self.assertEqual(len(raw),FRAME);h.update(raw)
            self.assertEqual(f.read(1),b'')
        expected=subprocess.check_output([ffmpeg,'-nostdin','-v','error','-threads','1','-i',str(src),'-pix_fmt','yuv420p','-f','rawvideo','-'],timeout=30)
        self.assertEqual(len(expected),8*FRAME);self.assertEqual(h.hexdigest(),hashlib.sha256(expected).hexdigest())
    def test_publish_after_resource_pass_and_no_overwrite(self):
        sha=self.write();out=self.root/'out.ivf'
        ident=digest(self.c)
        def invoke(cmd,log):
            stage=Path(log.name).parent;dest=stage/'encode';dest.mkdir()
            data=b'fixture-only';(dest/'selected.ivf').write_bytes(data)
            ledger=b'fixture ledger';(dest/'frames.jsonl').write_bytes(ledger)
            (dest/'report.json').write_text(json.dumps(dict(frames=8,dual_decoder_exact=True,product_qualified=False,
                ivf_sha256=hashlib.sha256(data).hexdigest(),ledger_sha256=hashlib.sha256(ledger).hexdigest(),
                context=dict(cli_manifest_id=ident))))
            (stage/'encode.resource.json').write_text(json.dumps(dict(status='SCOPED_RESOURCE_PASS',exit_code=0,step=dict(cli_manifest_id=ident))))
        with patch.dict('os.environ',{'R5_D01_SCOPED_MANIFEST_SHA256':sha}),patch('gpu_av1_cli.pin_files',return_value={}),patch('panel_host.load_witness'),patch('panel_host.PanelHost') as host:
            h=host.return_value;h.lease.return_value=nullcontext();h.invoke.side_effect=invoke
            r=scoped_service(self.manifest,sha,out,'unused',input_path=self.raw)
            self.assertEqual(out.read_bytes(),b'fixture-only');self.assertTrue(Path(r['receipt']).is_file())
            with self.assertRaisesRegex(ValueError,'fresh CLI output'):scoped_service(self.manifest,sha,out,'unused',input_path=self.raw)
            self.assertEqual(out.read_bytes(),b'fixture-only')
            def fail(cmd,log):
                invoke(cmd,log);(Path(log.name).parent/'encode.resource.json').write_text('{}')
            h.invoke.side_effect=fail
            other=self.root/'bad.ivf'
            with self.assertRaises(KeyError):scoped_service(self.manifest,sha,other,'unused',input_path=self.raw)
            self.assertFalse(other.exists())
if __name__=='__main__':unittest.main()
