import unittest
from unittest.mock import patch
from types import SimpleNamespace
from test_gpu_av1_file_cli import FileTests
from gpu_av1_cli import read_config,execute_scoped

class MotionBatchTests(FileTests):
    def test_explicit_manifest_scope(self):
        self.c.update(gop=120,batch_score=True,route='rolling-motion')
        c=read_config(self.manifest,self.write())
        with patch('gpu_av1_cli.pin_files',return_value={}),patch('os.sched_getaffinity',return_value={0}),patch.dict('os.environ',{'OMP_NUM_THREADS':'1'}),patch('wide_pipeline_entry.execute',return_value={'ok':True}) as fn:
            execute_scoped(c,self.root/'result',authorize=lambda _:True)
            self.assertIs(fn.call_args.kwargs['batch_score'],True)
        self.c.pop('gop')
        with self.assertRaisesRegex(ValueError,'batch scope'):read_config(self.manifest,self.write())
        self.c.update(gop=120,route='rolling-sm70')
        with self.assertRaisesRegex(ValueError,'batch scope'):read_config(self.manifest,self.write())
    def test_resident_requires_batch(self):
        self.c.update(gop=120,route='rolling-motion',resident_score=True)
        with self.assertRaisesRegex(ValueError,'resident score scope'):read_config(self.manifest,self.write())
        self.c['batch_score']=True
        c=read_config(self.manifest,self.write())
        with patch('gpu_av1_cli.pin_files',return_value={}),patch('os.sched_getaffinity',return_value={0}),patch.dict('os.environ',{'OMP_NUM_THREADS':'1'}),patch('wide_pipeline_entry.execute',return_value={'ok':True}) as fn:
            execute_scoped(c,self.root/'result',authorize=lambda _:True)
            self.assertIs(fn.call_args.kwargs['resident_score'],True)
        import encode_cli
        from adaptive_gpu import AdaptiveGPU
        with patch('adaptive_gpu.Device') as device:
            with self.assertRaisesRegex(RuntimeError,'resident motion requires batch'):
                AdaptiveGPU(b'',SimpleNamespace(geometry=(1920,1088)),wide_motion=True,wide_motion_resident=True)
            device.assert_not_called()
    def test_provider_fail_closed_before_device(self):
        import encode_cli
        from adaptive_gpu import AdaptiveGPU
        for geometry,motion,fixed in (((640,384),True,False),((1920,1088),False,False),((1920,1088),True,True)):
            with patch('adaptive_gpu.Device') as device:
                with self.assertRaisesRegex(RuntimeError,'motion batch scope'):
                    AdaptiveGPU(b'',SimpleNamespace(geometry=geometry),fixed,wide_motion=motion,wide_motion_batch=True)
                device.assert_not_called()
if __name__=='__main__':unittest.main()
