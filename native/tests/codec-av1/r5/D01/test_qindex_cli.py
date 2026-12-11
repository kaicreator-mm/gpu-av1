import unittest
from unittest.mock import patch
from test_gpu_av1_file_cli import FileTests
from gpu_av1_cli import read_config,execute_scoped
from wide_pipeline import run
class QuantizerTests(FileTests):
    def test_qindex_admission_and_dispatch(self):
        for q in (8,80,128,192,240,252):
            self.c['qindex']=q
            c=read_config(self.manifest,self.write())
            with patch('gpu_av1_cli.pin_files',return_value={}),patch('os.sched_getaffinity',return_value={0}),patch.dict('os.environ',{'OMP_NUM_THREADS':'1'}),patch('wide_pipeline_entry.execute',return_value={'ok':True}) as fn:
                execute_scoped(c,self.root/'result',authorize=lambda _:True)
                self.assertEqual(fn.call_args.kwargs['qindex'],q)
        for q in (True,0,256,191):
            self.c['qindex']=q
            with self.assertRaisesRegex(ValueError,'qindex scope'):read_config(self.manifest,self.write())
    def test_pipeline_rejects_before_output(self):
        with self.assertRaisesRegex(ValueError,'pipeline qindex scope'):
            run(None,self.root/'result',frames=8,plan={},assets={},context={},pad=None,expected_source_sha256='0'*64,qindex=256)
        self.assertFalse((self.root/'result').exists())
if __name__=='__main__':unittest.main()
