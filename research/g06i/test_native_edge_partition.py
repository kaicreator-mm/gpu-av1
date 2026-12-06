"""Scoped native 1080 key and GLOBALMV partition boundary tests."""
import unittest
from encode_cli import NativeCPU,execute
import adaptive_partition as ap
import ac_wire as ac
G=(1920,1088)
class Tests(unittest.TestCase):
    def test_bottom_sign_context(self):
        # Above negative 16 visible 4x4 units, left positive 14 -> negative.
        cells={(x,y):(64,0,[(1,cat)]*3,(0,0)) for x,y,cat in [(2,31,1),(3,31,1),(1,32,2),(1,33,2)]}
        t=ap.Trial([],cells,G,1,16,0,1080)
        for p in range(3):self.assertEqual(t.coeff_profile(p,2,32,64)['sign_ctx'],1)
        self.assertEqual(ap.Trial([],cells,G,1,16,0).coeff_profile(0,2,32,64)['sign_ctx'],0)
    def test_bottom_dc_extension(self):
        out=[bytearray(G[0]*G[1]),bytearray(G[0]*G[1]//4),bytearray(G[0]*G[1]//4)]
        for p,n in enumerate((64,32,32)):
            w=G[0] if not p else G[0]//2;vh=1080 if not p else 540
            for y in range(vh-n,vh):out[p][y*w+n-1]=80
            for y in range(vh,G[1] if not p else G[1]//2):out[p][y*w+n-1]=240
            for x in range(n,n*2):out[p][(16*n-1)*w+x]=80
        t=ap.Trial(out,{},G,1,16,0,1080)
        self.assertEqual(t.prediction(0,64,1024,64),80);self.assertEqual(t.prediction(1,32,512,32),80)
    def test_unsupported_edge_profiles(self):
        with self.assertRaisesRegex(RuntimeError,'DC intra'):execute(None,None,None,None,adaptive=True,visible_geometry=(1920,1080),intra_tx=True,directional=True)
        with self.assertRaisesRegex(RuntimeError,'aligned adaptive backend'):execute(None,None,None,None,adaptive_inter=True,visible_geometry=(1920,1080),tx_select=2,half=True)
    def test_native_inter_restricted_modes(self):
        for kw in (dict(half=True),dict(tx_select=2,half=True),dict(deblock_level=8),dict(cubin=b"gpu",adaptive=True),dict(cubin=b"gpu",gpu_adaptive=True,adaptive=True,partition_motion=True,half=True,deblock_level=8)):
            with self.subTest(kw=kw),self.assertRaisesRegex(RuntimeError,"aligned adaptive backend"):
                execute(None,None,None,None,adaptive_inter=True,visible_geometry=(1920,1080),**kw)
    def test_native_cuda_policy(self):
        from adaptive_gpu import native_adaptive_policy
        native_adaptive_policy(G,{})
        native_adaptive_policy(G,{"GPU_AV1_EXPERIMENTAL_FRONTIER":"1"})
        native_adaptive_policy(G,{"GPU_AV1_EXPERIMENTAL_FRONTIER":"1","GPU_AV1_EXPERIMENTAL_CHILD_WAVES":"1"})
        with self.assertRaises(RuntimeError):native_adaptive_policy(G,{"GPU_AV1_EXPERIMENTAL_FRONTIER":"1","GPU_AV1_EXPERIMENTAL_RESIDENT_SOURCE":"1"})
        native_adaptive_policy(G,{"GPU_AV1_EXPERIMENTAL_FRONTIER":"1","GPU_AV1_EXPERIMENTAL_CHILD_WAVES":"1","GPU_AV1_EXPERIMENTAL_SMALL_SCORE":"1"})
        with self.assertRaises(RuntimeError):native_adaptive_policy(G,{"GPU_AV1_EXPERIMENTAL_FRONTIER":"1","GPU_AV1_EXPERIMENTAL_SMALL_SCORE":"1"})
        with self.assertRaises(RuntimeError):native_adaptive_policy(G,{"GPU_AV1_EXPERIMENTAL_FRONTIER":"1","GPU_AV1_EXPERIMENTAL_CHILD_WAVES":"1","GPU_AV1_EXPERIMENTAL_SMALL_SCORE":"1","GPU_AV1_EXPERIMENTAL_SERIAL":"1"})
        for f in ("COMPACT_WAVES","CHILD_WAVES","RESIDENT_SOURCE","SMALL_SCORE","LOOP_FILTERS","FILTER_CHAIN","RESOURCE_POLICY","SERIAL","CODEC_OPERATIONS"):
            env={"GPU_AV1_EXPERIMENTAL_"+f:"1"}
            with self.subTest(f=f),self.assertRaisesRegex(RuntimeError,"baseline CUDA compact/event"):
                native_adaptive_policy(G,env)
            native_adaptive_policy((640,384),env)
    def test_bottom_inter_profile(self):
        cells={(x,y):(64,0,[(1,cat)]*3,(0,0)) for x,y,cat in [(2,31,1),(3,31,1),(1,32,2),(1,33,2)]}
        t=ap.Trial([],cells,G,1,16,1,1080)
        for p in range(3):self.assertEqual(t.coeff_profile(p,2,32,64,True)['sign_ctx'],1)
        self.assertIn('tx_type_cdf',t.coeff_profile(0,2,32,32,True))
    def test_bottom_tx32_context(self):
        import intra_tx as itx
        t=ap.Trial([],{},G,1,16,0,1080)
        self.assertEqual(ap.sub_sign_weights(t,32),[8,8]);self.assertEqual(ap.sub_sign_weights(t,33),[8,6])
        local={(2,32):(1,1),(1,33):(1,2)}
        self.assertEqual(ap.sub_tx_profile(t,2,33,local)['sign_ctx'],1)
        self.assertEqual(itx.profile(t,2,33,local)['sign_ctx'],1)
        self.assertNotIn('tx_type_cdf',itx.profile(t,2,33,local))
    def test_bottom_tx32_prediction(self):
        import intra_tx as itx
        from unittest.mock import patch
        t=ap.Trial([],{},G,1,16,0,1080)
        with patch.object(t,'edge',side_effect=lambda p,x,y:80 if y<1080 else 240):
            parts=[{'recon':[80]*1024},{'recon':[80]*1024},{'recon':[80]*768+[240]*256}]
            self.assertEqual(itx.predict(t,2,32,0,1,parts),80)
            self.assertEqual(itx.predict(t,2,32,1,1,parts),80)
    def test_native_motion_candidate_visible_bounds(self):
        import partition_mv as pm
        self.assertTrue(pm.native_candidate((16,16),2,2,64,G,16,1080))
        self.assertTrue(pm.native_candidate((0,16),2,30,64,G,16,1080))
        self.assertFalse(pm.native_candidate((0,16),2,32,64,G,16,1080))
        self.assertTrue(pm.legal((256,0),2,31,64,G,32))
        self.assertFalse(pm.native_candidate((256,0),2,31,64,G,32,1080))
        self.assertTrue(pm.native_candidate((256,0),2,31,64,G,32,None))
    def test_native_tx16_sign_weights(self):
        import tx_tree as tree
        t=ap.Trial([],{},G,1,16,1,1080)
        self.assertEqual(tree.sign_weights(t,64,64),[4,4,4,4,4,4,4,2])
        self.assertEqual(tree.sign_weights(t,66,32),[4,4,4,2])
        self.assertEqual(tree.sign_weights(t,67,16),[4,2])
        local={(4,66):(16,(1,1)),(3,67):(16,(1,2))}
        self.assertEqual(tree.profile(t,local,4,67,16,64)['sign_ctx'],1)
        self.assertEqual(tree.profile(ap.Trial([],{},G,1,16,1),local,4,67,16,64)['sign_ctx'],0)
        with self.assertRaises(RuntimeError):tree.sign_weights(t,68,16)
    def test_weighted_context_signs(self):
        for p,n,step in [(0,64,8),(1,32,4)]:
            for left in (1,2):
                a=[(0,3-left)]*2;l=[(0,left)]*2
                self.assertEqual(ap.profile(n,p,a,l,sign_weights=[step,step,step,step-1])['sign_ctx'],3-left)
        with self.assertRaises(RuntimeError):ap.profile(64,0,[(0,0)],[(0,0)],sign_weights=[1,0])
if __name__=='__main__':unittest.main(verbosity=2)
