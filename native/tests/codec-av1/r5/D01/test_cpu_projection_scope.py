import unittest
from unittest.mock import patch
from test_gpu_av1_file_cli import FileTests
from gpu_av1_cli import read_config,execute_scoped
class Projection(FileTests):
    def test_explicit_projection_scope(self):
        self.c['cpu_projection']='avx2'
        with self.assertRaisesRegex(ValueError,'CPU projection scope'):read_config(self.manifest,self.write())
        self.c.update(gop=120,route='rolling-motion')
        c=read_config(self.manifest,self.write())
        with patch('gpu_av1_cli.pin_files',return_value={}),patch('os.sched_getaffinity',return_value={0}),patch.dict('os.environ',{'OMP_NUM_THREADS':'1'}),patch('wide_pipeline_entry.execute',return_value={'ok':True}) as fn:
            execute_scoped(c,self.root/'result',authorize=lambda _:True)
            self.assertEqual(fn.call_args.kwargs['cpu_projection'],'avx2')
        self.c['cpu_projection']='auto'
        with self.assertRaisesRegex(ValueError,'CPU projection scope'):read_config(self.manifest,self.write())
