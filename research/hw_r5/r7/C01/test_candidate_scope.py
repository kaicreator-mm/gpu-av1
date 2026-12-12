import unittest
from types import SimpleNamespace
from unittest.mock import patch
import persistent_stream_io as io
import wide_frontier_binding as binding
from candidate_scope import candidate_scope,run_candidate
from double_ordered_io import DoubleOrderedIO
class Tests(unittest.TestCase):
    def test_scope_and_restore(self):
        old_io=io.OrderedIO;old_binding=binding.RollingWaveBinding
        with self.assertRaises(RuntimeError):
            with candidate_scope(double_io=True,deferred=True):
                self.assertIs(io.OrderedIO,DoubleOrderedIO)
                self.assertTrue(issubclass(binding.RollingWaveBinding,old_binding))
                with patch("candidate_scope.bind_deferred") as bind:
                    g=SimpleNamespace(submit_score_wave=lambda x:x,consume_score_wave=lambda t,r:r)
                    owner=object();wrapper=binding.RollingWaveBinding(g,owner)
                    bind.assert_called_once_with(g);self.assertIs(wrapper.owner,owner)
                raise RuntimeError("scope failure")
        self.assertIs(io.OrderedIO,old_io);self.assertIs(binding.RollingWaveBinding,old_binding)
    def test_real_entry_interface(self):
        import wide_persistent
        old=binding.RollingWaveBinding
        def run(source,out,**kwargs):
            self.assertIs(io.OrderedIO,DoubleOrderedIO)
            self.assertIsNot(binding.RollingWaveBinding,old)
            self.assertEqual(kwargs["context_info"],dict(provenance="test",r7_double_io=True,r7_deferred=True))
            return "sentinel"
        with patch.object(wide_persistent,"run",run):
            self.assertEqual(run_candidate(None,None,double_io=True,deferred=True,
                stream_ordered_io=True,motion_trials=True,resident_score=True,batch_score=True,
                context_info=dict(provenance="test")),"sentinel")
        self.assertIs(binding.RollingWaveBinding,old)
    def test_hybrid_binding(self):
        with candidate_scope(double_io=False,deferred=True,hybrid=True):
            with patch("candidate_scope.bind_deferred") as bind:
                g=SimpleNamespace(submit_score_wave=lambda x:x,consume_score_wave=lambda t,r:r)
                binding.RollingWaveBinding(g,object())
                bind.assert_called_once_with(g,hybrid=True)
        with self.assertRaises(ValueError):
            with candidate_scope(double_io=True,deferred=False,hybrid=True):pass
    def test_wrong_route(self):
        with self.assertRaises(ValueError):run_candidate(None,None,double_io=True,deferred=True,context_info={})
if __name__=="__main__":unittest.main()
