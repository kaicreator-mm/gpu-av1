import hashlib, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from wide_pipeline import validate_strategy, lane_strategy, verify_strategy

class StrategyTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        p=Path(self.tmp.name)/'asset';p.write_bytes(b'asset')
        self.pin=dict(path=str(p),sha256=hashlib.sha256(b'asset').hexdigest())
        self.graph={k:self.pin for k in ('rank','graph','bridge','entropy','resident','resident_cubin')}
        self.plan=dict(lanes=[dict(route='rolling-cpu'),dict(route='rolling-sm70')])
    def test_same_semantics_different_physical_placement(self):
        s=validate_strategy(self.plan,self.graph,self.pin,True)
        a=lane_strategy(s,'rolling-cpu');b=lane_strategy(s,'rolling-sm70')
        self.assertEqual(set(a['graph_pins']),{'rank','graph','bridge','entropy'})
        self.assertEqual(b['graph_pins'],self.graph);self.assertEqual(a['filter_pin'],b['filter_pin'])
        self.assertFalse(a['gpu_filters']);self.assertTrue(b['gpu_filters'])
    def test_unsupported_combination_and_asset_drift(self):
        with self.assertRaisesRegex(ValueError,'frontier'):
            validate_strategy(dict(lanes=[dict(route='rolling-frontier')]),self.graph)
        with self.assertRaisesRegex(ValueError,'requires GPU'):
            validate_strategy(dict(lanes=[dict(route='rolling-cpu')]),self.graph)
        with self.assertRaisesRegex(ValueError,'GPU filter'):
            validate_strategy(self.plan,gpu_filters=True)
        Path(self.pin['path']).write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'asset drift'):
            validate_strategy(self.plan,self.graph)
    def test_proof_missing_or_unexpected(self):
        with self.assertRaisesRegex(ValueError,'unexpected GOP graph'):
            verify_strategy([],dict(wide_graph={}),dict(graph_pins=None,filter_pin=None,gpu_filters=False))
        with self.assertRaisesRegex(ValueError,'GOP graph receipt'):
            with patch('wide_region_graph.verify_graph_frames',return_value=dict(inter_frames=1)):
                verify_strategy([],{},dict(graph_pins=self.graph,filter_pin=None,gpu_filters=False))
        with self.assertRaisesRegex(ValueError,'GOP resident coverage'):
            with patch('wide_region_graph.verify_graph_frames',return_value=dict(inter_frames=1)):
                verify_strategy([],dict(wide_graph=dict(inter_frames=1)),dict(graph_pins=self.graph,filter_pin=None,gpu_filters=False))
        with self.assertRaisesRegex(ValueError,'GOP filter receipt'):
            with patch('wide_filters.verify_filter_frames',return_value=dict(provider='native-cpu-visible')):
                verify_strategy([],{},dict(graph_pins=None,filter_pin=self.pin,gpu_filters=False))

if __name__=='__main__':unittest.main()
