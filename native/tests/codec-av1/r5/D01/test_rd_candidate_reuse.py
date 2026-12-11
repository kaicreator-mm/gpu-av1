import unittest
from copy import deepcopy
from types import SimpleNamespace
from rd_candidate_reuse import ResidualMemo,RegionResidualReuse,copy_value,compile_copy,ProfileKeys

class MemoTest(unittest.TestCase):
    def setUp(self):
        self.native=SimpleNamespace(qindex=208);self.actual=0
        def original(*args):
            self.actual+=1
            return [{'coeff':[1,2],'recon':[3,4],'rows':[({'symbol':1},[1,32768])]}]
        self.original=original
        self.args=[self.native,bytes(256),bytes(256),16,1,2,4,1,7,{'cdf':[1,32768]},True]
    def test_exact_hit_mutation_isolated(self):
        m=ResidualMemo(self.original);a=m(*self.args);a[0]['coeff'][0]=9;a[0]['rows'][0][0]['symbol']=0
        b=m(*self.args);self.assertEqual(b[0]['coeff'],[1,2]);self.assertEqual(b[0]['rows'][0][0]['symbol'],1)
        b[0]['recon'][0]=0;self.assertEqual(m(*self.args)[0]['recon'],[3,4]);self.assertEqual((self.actual,m.hits,m.misses),(1,2,1))
    def test_context_prediction_ordinal_misses(self):
        m=ResidualMemo(self.original);m(*self.args)
        for pos,value in ((2,bytes([1])*256),(8,8),(9,{'cdf':[2,32768]})):
            a=self.args.copy();a[pos]=value;m(*a)
        self.assertEqual((m.hits,m.misses),(0,4))
    def test_region_drift(self):
        m=ResidualMemo(self.original);m(*self.args);a=self.args.copy();a[5]=3
        with self.assertRaisesRegex(ValueError,'owner drift'):m(*a)
    def test_bound(self):
        m=ResidualMemo(self.original)
        for i in range(12):a=self.args.copy();a[8]=i;m(*a)
        with self.assertRaisesRegex(ValueError,'cache bound'):m(*self.args[:8],100,*self.args[9:])
    def test_wrapper_preserves_commit_and_origin(self):
        p=SimpleNamespace(orig=self.original);events=[]
        class G:
            def execute(self,p,x,y,size,blocks,select,commit,**kw):
                events.append('prepare');j=select();commit(j);return {'proofs':3}
        g=RegionResidualReuse(G())
        def select():
            p.orig(*self.args);p.orig(*self.args);events.append('select');return 1
        def commit(j):
            self.assertIs(p.orig,self.original);events.append(j)
        for _ in range(2):self.assertEqual(g.execute(p,2,4,32,[1],select,commit),{'proofs':3})
        r=g.finish();self.assertEqual((r['regions'],r['logical_calls'],r['physical_calls'],r['hits'],r['peak_entries']),(2,4,2,2,1))
        self.assertEqual(events,['prepare','select',1]*2)
    def test_failure_latches(self):
        p=SimpleNamespace(orig=self.original)
        class G:
            def execute(self,p,x,y,size,blocks,select,commit,**kw):return select()
        g=RegionResidualReuse(G())
        def fail():p.orig(*self.args);raise RuntimeError('failure')
        with self.assertRaisesRegex(RuntimeError,'failure'):g.execute(p,2,4,32,[1],fail,None)
        self.assertIs(p.orig,self.original)
        with self.assertRaisesRegex(ValueError,'unavailable'):g.execute(p,2,4,32,[1],fail,None)
        with self.assertRaisesRegex(ValueError,'terminal'):g.finish()
    def test_copy_native_shaped_record(self):
        value=[dict(coeff=[0]*1024,recon=list(range(256))*16,sse=17,bits=2.25,
                    rows=[({'field':'coeff','symbol':1,'context':(0,1)},[1,32768])],
                    context=(0,1),nonzero=True,key=(0,)*16,dc_q=1,sse_dc=18)]
        copy=copy_value(value);self.assertEqual(copy,deepcopy(value))
        copy[0]['coeff'][0]=4;copy[0]['recon'][1]=9;copy[0]['rows'][0][1][0]=8
        self.assertEqual((value[0]['coeff'][0],value[0]['recon'][1],value[0]['rows'][0][1][0]),(0,1,1))
    def test_copy_unknown_rejected(self):
        with self.assertRaisesRegex(ValueError,'unsupported residual'):copy_value({'a':object()})
        with self.assertRaisesRegex(ValueError,'record keys'):copy_value({1:2})
    def test_compiled_snapshot_isolation(self):
        value=[dict(coeff=[1,2],recon=[3,4],rows=[({'symbol':1},[1,32768])],context=(0,1))]
        expected=deepcopy(value);materialize=compile_copy(value)
        value[0]['coeff'][0]=9;value[0]['rows'][0][0]['symbol']=0
        first=materialize();self.assertEqual(first,expected)
        first[0]['recon'][0]=0;first[0]['rows'][0][1][0]=99
        self.assertEqual(materialize(),expected)
    def test_compiled_snapshot_types(self):
        value={'nested':([1,2],{'rows':[(1,[3,4])]}),'atomic':(1,False,None,b'a')}
        materialize=compile_copy(value);copy=materialize();self.assertEqual(copy,value)
        copy['nested'][0][0]=9;copy['nested'][1]['rows'][0][1][0]=8
        self.assertEqual(materialize(),value)
        with self.assertRaisesRegex(ValueError,'unsupported residual'):compile_copy({'a':[object()]})
        with self.assertRaisesRegex(ValueError,'record keys'):compile_copy({1:2})
    def test_profile_alias_order_and_mutation(self):
        p=ProfileKeys();a={'a':[1,32768],'b':2};k=p.key(a)
        self.assertEqual(p.key({'b':2,'a':[1,32768]}),k)
        self.assertEqual(p.key(a),k);a['a'][0]=2
        self.assertNotEqual(p.key(a),k);a['a'][0]=1;self.assertEqual(p.key(a),k)
    def test_profile_alias_exact_types(self):
        p=ProfileKeys();keys=[p.key({'a':v}) for v in (1,True,1.0,False,0,-0.0,0.0)]
        self.assertEqual(len(set(keys)),7)
        with self.assertRaises(ValueError):p.key({'a':float('nan')})
        with self.assertRaises(TypeError):p.key({'a':object()})
    def test_profile_alias_bound_and_fallback(self):
        p=ProfileKeys()
        for i in range(20):self.assertEqual(p.key({'a':i}),'{'+'"a":'+str(i)+'}')
        self.assertEqual(len(p.aliases),12);self.assertEqual(p.key({'a':19}),'{'+'"a":19}')
        with self.assertRaisesRegex(ValueError,'context bound'):p.key({'a':'x'*131072})
    def test_profile_alias_no_reference_topology_dependency(self):
        p=ProfileKeys();a=[1,32768]
        self.assertEqual(p.key({'a':a,'b':a}),p.key({'a':[1,32768],'b':[1,32768]}))
        self.assertEqual(len(p.aliases),1)
if __name__=='__main__':unittest.main()
