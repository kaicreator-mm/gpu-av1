import copy
import unittest
from schedule_portfolio import inventory, bind_candidate, Knobs, digest, bind_runtime

class PortfolioTest(unittest.TestCase):
    def setUp(self):
        self.scope=dict(head='a'*40,protocol='b'*64,source='c'*64,assets='d'*64,frames=18,purpose='calibration')
    def make(self, **kw):
        args=dict(graph_cpu=True,sm70=True,coexistence=True,host_prefetch=True);args.update(kw)
        return inventory(scope=self.scope,**args)
    def test_finite_and_deterministic(self):
        a=self.make();self.assertEqual(a,self.make());self.assertEqual(len(a['candidates']),6)
        self.assertEqual(a['candidates'][0]['knobs'],dict(route='cpu',filter_window=1,io_window=1,native_window=1,region_cache=False,rd_reuse=False,fast_projection=False,prediction_reuse=False,resident_window=1,direct_handoff=False,gpu_rd_score=False))
        self.assertIsNone(a['selection'])
    def test_cpu_only(self):
        self.assertEqual(len(self.make(graph_cpu=False,sm70=False,coexistence=False)['candidates']),1)
    def test_no_context_coexistence(self):
        a=self.make(coexistence=False);self.assertEqual(len(a['candidates']),4)
        self.assertTrue(all(r['knobs']['filter_window']==1 for r in a['candidates']))
    def test_no_prefetch(self):
        self.assertEqual(len(self.make(host_prefetch=False)['candidates']),3)
    def test_capability_invalid(self):
        with self.assertRaises(ValueError):self.make(graph_cpu=False)
    def test_holdout_rejected(self):
        self.scope['purpose']='holdout'
        with self.assertRaisesRegex(ValueError,'calibration only'):self.make()
    def test_exact_bind(self):
        a=self.make();r=a['candidates'][-1];k=Knobs(**r['knobs'])
        b=bind_candidate(a,r['candidate_id'],scope=self.scope,knobs=k)
        self.assertFalse(b['formal_authority']);self.assertEqual(b['knobs'],r['knobs'])
        with self.assertRaisesRegex(ValueError,'candidate mismatch'):bind_candidate(a,r['candidate_id'],scope=self.scope,knobs=Knobs('cpu'))
    def test_tamper(self):
        a=self.make();r=a['candidates'][-1];k=Knobs(**r['knobs']);cid=r['candidate_id'];r['arguments'].append('--wrong')
        with self.assertRaisesRegex(ValueError,'inventory identity'):bind_candidate(a,cid,scope=self.scope,knobs=k)
        a['inventory_id']=digest(a['candidates'])
        with self.assertRaisesRegex(ValueError,'candidate mismatch'):bind_candidate(a,cid,scope=self.scope,knobs=k)

    def test_runtime_asset_binding(self):
        assets={'cpu':{'native':'1'*64,'graph':None}, 'graph-cpu':{'native':'1'*64,'graph':{'rank':'2'*64}}}
        self.scope['assets']=digest(assets)
        a=self.make(sm70=False,coexistence=False);r=a['candidates'][1];k=Knobs(**r['knobs'])
        args=dict(head=self.scope['head'],protocol=self.scope['protocol'],source=self.scope['source'],frames=18,
                  assets=assets,actual_assets=assets['graph-cpu'],knobs=k)
        self.assertEqual(bind_runtime(a,r['candidate_id'],**args)['candidate_id'],r['candidate_id'])
        args['actual_assets']={'native':'3'*64,'graph':None}
        with self.assertRaisesRegex(ValueError,'route asset drift'):bind_runtime(a,r['candidate_id'],**args)
    def test_runtime_source_drift(self):
        assets={'cpu':{'native':'1'*64,'graph':None}};self.scope['assets']=digest(assets)
        a=self.make(graph_cpu=False,sm70=False,coexistence=False);r=a['candidates'][0]
        with self.assertRaisesRegex(ValueError,'inventory identity'):
            bind_runtime(a,r['candidate_id'],head=self.scope['head'],protocol=self.scope['protocol'],source='f'*64,
                         frames=18,assets=assets,actual_assets=assets['cpu'],knobs=Knobs('cpu'))

    def test_cache_candidates_separate(self):
        a=self.make(region_cache=True)
        self.assertEqual(len(a['candidates']),8)
        self.assertEqual([r['knobs']['route'] for r in a['candidates'] if r['knobs']['region_cache']],['graph-cpu','graph-sm70'])
        self.assertIn('--region-cache',a['candidates'][-1]['arguments'])
        self.assertEqual(len({r['candidate_id'] for r in a['candidates']}),8)
    def test_cache_asset_identity(self):
        cold={'native':'1'*64,'graph':{'rank':'2'*64}}
        hot={'native':'1'*64,'graph':{'rank':'2'*64,'region_session':'3'*64}}
        assets={'graph-cpu':cold,'graph-cpu+cache':hot}
        self.scope['assets']=digest(assets)
        a=self.make(sm70=False,coexistence=False,region_cache=True);r=a['candidates'][-1]
        args=dict(head=self.scope['head'],protocol=self.scope['protocol'],source=self.scope['source'],frames=18,assets=assets,actual_assets=hot,knobs=Knobs(**r['knobs']))
        self.assertEqual(bind_runtime(a,r['candidate_id'],**args)['candidate_id'],r['candidate_id'])
        args['actual_assets']=cold
        with self.assertRaisesRegex(ValueError,'route asset drift'):bind_runtime(a,r['candidate_id'],**args)
        args['assets']={'graph-cpu+cache':cold};args['actual_assets']=cold
        with self.assertRaisesRegex(ValueError,'cache asset identity'):bind_runtime(a,r['candidate_id'],**args)

    def test_rd_reuse_candidates(self):
        a=self.make(region_cache=True,rd_reuse=True)
        self.assertEqual(len(a['candidates']),10)
        hot=[r for r in a['candidates'] if r['knobs']['rd_reuse']]
        self.assertEqual([r['knobs']['route'] for r in hot],['graph-cpu','graph-sm70'])
        self.assertTrue(all(r['knobs']['region_cache'] and '--rd-reuse' in r['arguments'] for r in hot))
        self.assertEqual(len({r['candidate_id'] for r in a['candidates']}),10)
        with self.assertRaises(ValueError):self.make(graph_cpu=False,sm70=False,coexistence=False,rd_reuse=True)
    def test_rd_reuse_binding(self):
        assets={'graph-cpu':{'native':'1'*64,'graph':{'rank':'2'*64}}}
        self.scope['assets']=digest(assets)
        a=self.make(sm70=False,coexistence=False,rd_reuse=True);r=a['candidates'][-1]
        args=dict(head=self.scope['head'],protocol=self.scope['protocol'],source=self.scope['source'],frames=18,assets=assets,actual_assets=assets['graph-cpu'])
        self.assertEqual(bind_runtime(a,r['candidate_id'],knobs=Knobs(**r['knobs']),**args)['candidate_id'],r['candidate_id'])
        with self.assertRaisesRegex(ValueError,'candidate mismatch'):bind_runtime(a,r['candidate_id'],knobs=Knobs('graph-cpu'),**args)
        with self.assertRaisesRegex(ValueError,'RD reuse route'):Knobs('cpu',rd_reuse=True).asset_key()

    def test_fast_projection_candidates(self):
        a=self.make(region_cache=True,rd_reuse=True,fast_projection=True)
        self.assertEqual(len(a['candidates']),12)
        fast=[r for r in a['candidates'] if r['knobs']['fast_projection']]
        self.assertEqual([r['knobs']['route'] for r in fast],['graph-cpu','graph-sm70'])
        self.assertTrue(all(r['knobs']['rd_reuse'] and r['knobs']['region_cache'] and '--fast-projection' in r['arguments'] for r in fast))
        self.assertEqual(len({r['candidate_id'] for r in a['candidates']}),12)
        self.assertIsNone(a['selection'])
        with self.assertRaisesRegex(ValueError,'fast projection graph dependency'):self.make(graph_cpu=False,sm70=False,coexistence=False,fast_projection=True)
    def test_fast_projection_bound_no_silent_substitution(self):
        assets={'graph-cpu':{'native':'1'*64,'graph':{'rank':'2'*64}}}
        self.scope['assets']=digest(assets)
        a=self.make(sm70=False,coexistence=False,fast_projection=True);r=a['candidates'][-1]
        args=dict(head=self.scope['head'],protocol=self.scope['protocol'],source=self.scope['source'],frames=18,assets=assets,actual_assets=assets['graph-cpu'])
        self.assertEqual(bind_runtime(a,r['candidate_id'],knobs=Knobs(**r['knobs']),**args)['candidate_id'],r['candidate_id'])
        with self.assertRaisesRegex(ValueError,'candidate mismatch'):bind_runtime(a,r['candidate_id'],knobs=Knobs('graph-cpu'),**args)
        with self.assertRaisesRegex(ValueError,'fast projection route'):Knobs('cpu',fast_projection=True).asset_key()

    def test_resident_score_control_and_prediction_candidates(self):
        a=self.make(region_cache=True,rd_reuse=True,fast_projection=True,prediction_reuse=True,resident_score=True)
        self.assertEqual(len(a['candidates']),16)
        pred=[r for r in a['candidates'] if r['knobs']['prediction_reuse']]
        self.assertEqual([r['knobs']['route'] for r in pred],['graph-cpu','graph-sm70'])
        resident=[r for r in a['candidates'] if r['knobs']['resident_window']!=1]
        self.assertEqual(len(resident),2)
        x,y=[r['knobs'].copy() for r in resident];self.assertFalse(x.pop('gpu_rd_score'));self.assertTrue(y.pop('gpu_rd_score'));self.assertEqual(x,y)
        self.assertTrue(x['direct_handoff']);self.assertFalse(x['prediction_reuse']);self.assertFalse(x['fast_projection'])
        self.assertIn('--gpu-rd-score',resident[1]['arguments']);self.assertNotIn('--gpu-rd-score',resident[0]['arguments'])
        self.assertEqual(len({r['candidate_id'] for r in a['candidates']}),16)
    def test_new_capability_dependencies(self):
        with self.assertRaisesRegex(ValueError,'prediction reuse capability'):self.make(prediction_reuse=True)
        with self.assertRaisesRegex(ValueError,'resident score capability'):self.make(resident_score=True)
        with self.assertRaisesRegex(ValueError,'resident score capability'):self.make(region_cache=True,rd_reuse=True,resident_score=True,coexistence=False)
        for k in (Knobs('graph-cpu',resident_window=2),Knobs('graph-sm70',filter_window=2,resident_window=2),Knobs('graph-sm70',direct_handoff=True),Knobs('graph-sm70',gpu_rd_score=True),Knobs('cpu',prediction_reuse=True)):
            with self.assertRaises(ValueError):k.asset_key()
    def test_resident_asset_and_exact_score_binding(self):
        hot={'native':'1'*64,'graph':{'rank':'2'*64,'region_session':'3'*64,'resident_window':'4'*64}}
        assets={'graph-sm70+cache+resident':hot};self.scope['assets']=digest(assets)
        a=self.make(region_cache=True,rd_reuse=True,resident_score=True);r=a['candidates'][-1]
        args=dict(head=self.scope['head'],protocol=self.scope['protocol'],source=self.scope['source'],frames=18,assets=assets,actual_assets=hot)
        k=Knobs(**r['knobs']);self.assertEqual(bind_runtime(a,r['candidate_id'],knobs=k,**args)['candidate_id'],r['candidate_id'])
        with self.assertRaisesRegex(ValueError,'candidate mismatch'):bind_runtime(a,r['candidate_id'],knobs=Knobs(**a['candidates'][-2]['knobs']),**args)
        cold=copy.deepcopy(hot);del cold['graph']['resident_window'];args['actual_assets']=cold
        with self.assertRaisesRegex(ValueError,'route asset drift'):bind_runtime(a,r['candidate_id'],knobs=k,**args)
        args['assets']={'graph-sm70+cache+resident':cold}
        with self.assertRaisesRegex(ValueError,'resident asset identity'):bind_runtime(a,r['candidate_id'],knobs=k,**args)

if __name__=='__main__':unittest.main()
