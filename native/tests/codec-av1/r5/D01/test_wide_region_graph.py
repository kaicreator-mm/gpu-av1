"""Scoped geometry/adapter tests; inherited providers are doubles here."""
import hashlib
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from wide_region_graph import (FRAME, INTERNAL, REGIONS, ZERO, geometry, vectors_for,
                               packed_block, portfolio_type, encode_inter, verify_graph_frames)


class Tests(unittest.TestCase):
    def test_visible_edge_and_count(self):
        self.assertEqual(REGIONS,2430)
        self.assertFalse(geometry(58,30,64));self.assertTrue(geometry(58,32,64))
        for args in ((0,32,32),(0,33,32),(59,32,64),(60,0,32),(0,34,32)):
            with self.assertRaises(ValueError):geometry(*args)
        def forbidden(*args):self.fail('partial region searched')
        n=SimpleNamespace(partition_search=forbidden)
        self.assertEqual(vectors_for(n,None,None,None,None,58,32,64),(ZERO,))

    def test_full_motion_visible_height(self):
        n=SimpleNamespace(partition_search=lambda *a:((16,0),0));seen=[]
        def refine(*a):seen.append(a[-1]);return (4,0)
        def legal(v,x,y,size,g,r,h,half):
            self.assertEqual((g,r,h,half),(INTERNAL,16,1080,True));return v!= (16,0)
        self.assertEqual(vectors_for(n,SimpleNamespace(native_candidate=legal),SimpleNamespace(refine_partition=refine),None,None,2,2,32),(ZERO,(4,0)))
        self.assertEqual(seen,[1080])
        w,h=INTERNAL;src=(bytes([1])*(w*h),bytes([2])*(w*h//4),bytes([3])*(w*h//4))
        def predict(ref,g,p,x,y,size,v,height):
            self.assertEqual((g,height),(INTERNAL,1080));return bytes([p+4])*(size//(1 if p==0 else 2))**2
        n.predict_partition=predict
        a,b=packed_block(n,None,src,None,2,2,64,(4,0))
        self.assertEqual(a,bytes([1])*4096+bytes([2])*1024+bytes([3])*1024)
        self.assertEqual(b,bytes([4])*4096+bytes([5])*1024+bytes([6])*1024)

    def test_actual_index_candidate_augmentation(self):
        key=lambda p,x,y,n,pred:(p,x,y,n,pred)
        class Base:
            def __init__(self,*args,**kwargs):
                self.resident=False;self.current={};self.added={};self.stats=dict(consumed=0,duplicates=0,sse_rejects=0,added=0)
                self.ap=SimpleNamespace(tx_rows=lambda v,p,x,y,i,prof:([i],(0,0)),rate=lambda r:1)
                self.ac=SimpleNamespace(scan_for=lambda n:[0])
                self.orig=lambda *a:[dict(coeff=[0],sse_dc=10,dc_q=0)]
        p=portfolio_type(Base,key)(index=3);raw=bytes(256);k=key(1,0,0,16,raw);p.current[k]=(raw,raw,([1],raw,1))
        out=p.augment(None,raw,raw,16,1,0,0,3,0,{},True)
        self.assertEqual((out[-1]['rows'],p.stats['added']),([3],1))
        with self.assertRaisesRegex(ValueError,'stale region'):p.augment(None,raw,raw,16,1,0,0,1,0,{},True)

    def test_complete_region_dispatch(self):
        raw=bytes(FRAME);w,h=INTERNAL;src=(raw[:w*h],raw[w*h:w*h*5//4],raw[w*h*5//4:]);calls=[]
        native=SimpleNamespace(geometry=INTERNAL,qindex=208,rd_lambda=1,partition_search=lambda *a:(ZERO,0))
        pm=SimpleNamespace(native_candidate=lambda *a:True);sub=SimpleNamespace(refine_partition=lambda *a:ZERO)
        def original(t,src,nat,x,y,size,ref,rd,search,radius,half,tx,intra):
            t.leaves.append(dict(mv=ZERO));t.sse+=1
        ap=SimpleNamespace(leaf=original,candidates=lambda *a:[],rate=lambda rows:0)
        def frame(source,index,nat,g,**kw):
            self.assertEqual((index,g,kw['visible_height']),(3,INTERNAL,1080))
            for by in range(17):
                for bx in range(30):
                    coords=[(2*bx,2*by,64)]+([(2*bx+dx,2*by+dy,32) for dy in range(2) for dx in range(2)] if by<16 else [])
                    for x,y,size in coords:
                        t=SimpleNamespace(index=index,visible_height=1080,local={},rows=[],leaves=[],planes=[],cells={},out=[],sse=0)
                        ap.leaf(t,src,nat,x,y,size,kw['reference'],True,source,16,True)
                        self.assertEqual(t.sse,1);calls.append((x,y,size))
            return b'tile',raw,dict(blocks=[])
        ap.encode_frame=frame
        class Portfolio:
            def __init__(self,*args,index):self.index=index;self.stats={'waves':0};self.digest=hashlib.sha256();self.device_stats=None
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def augment(self,*a):return []
            def selected(self,*a):return dict(selected=0,selected_nonzero_motion=0)
        def graph(p,x,y,size,blocks,select,commit,**kw):
            p.stats['waves']+=1;commit(select());return dict(computes=2,commits=1,proofs=3,retired=3,certificates=1,resident_bytes=262144)
        def rank(pool,cheap,k,**kw):return pool,{v:cheap(v) for v in pool}
        batch=SimpleNamespace(rank=lambda size,source,preds,pool,k:(pool,{v:0 for v in pool}))
        with patch('wide_region_graph.packed_block',side_effect=lambda n,ap,s,r,x,y,z,v:(bytes(z*z*3//2),bytes(z*z*3//2))),patch('wide_region_graph.vectors_for',return_value=(ZERO,)):
            _,_,_,p=encode_inter(raw,raw,3,native,ap=ap,pm=pm,subpel=sub,ac=None,batch=batch,graph=SimpleNamespace(execute=graph),bridge=None,portfolio_factory=Portfolio,rank=rank)
        self.assertEqual(len(set(calls)),REGIONS);self.assertEqual(p['graph_proofs'],3*REGIONS);self.assertEqual(p['partial_regions'],30);self.assertIs(ap.leaf,original)

    def test_graph_receipt_rejection(self):
        e=dict(symbols=1,payload_bytes=1,payload_sha256='a'*64)
        p=dict(regions=REGIONS,waves=REGIONS,partial_regions=30,evaluated=REGIONS,pool=REGIONS,projection_sha256='b'*64,projection_device=None)
        p.update({'graph_'+k:v*REGIONS for k,v in [('computes',2),('commits',1),('proofs',3),('retired',3),('certificates',1)]})
        rows=[dict(index=0,key=True,wide_graph=dict(entropy=e,projection=None)),dict(index=1,key=False,wide_graph=dict(entropy=e,projection=p))]
        self.assertEqual(verify_graph_frames(rows)['regions'],REGIONS)
        p['graph_proofs']-=1
        with self.assertRaisesRegex(ValueError,'completion receipt'):verify_graph_frames(rows)

if __name__=='__main__':unittest.main()
