"""Synthetic physical receipts; independent actual journal replay is separate."""
import copy
import unittest
from schedule_portfolio import Knobs
from schedule_evidence import GraphEvidence,COUNTS


def row():
    c=dict.fromkeys(COUNTS,0);c.update(regions=300,pool=600,evaluated=600,waves=300,ready=900,consumed=3000,
        graph_computes=600,graph_commits=300,graph_proofs=900,graph_retired=900,graph_certificates=300)
    c.update(projection_sha256='a'*64,device=None,handoff=None)
    return dict(index=1,key=False,recon_sha256='e'*64,evidence=dict(reference_sha256='b'*64,graph_proof=dict(projection=c,
        entropy=dict(symbols=123,payload_bytes=12,payload_sha256='c'*64),filters=[dict(stage=s,input_sha256='e'*64,output_sha256='e'*64) for s in ('deblock','cdef','restoration')],filter_device=None)))


def gpu_row(score=False):
    r=row();p=r['evidence']['graph_proof'];d=p['projection'];d['device']=dict(waves=300,items=900,h2d=773280,d2h=1000,launches=900,proofs=300,frame_complete=1,window_frames=1,reference_reused=0)
    d['handoff']=dict(mode='direct_resident_binding',frame_bytes=368640,handoff_h2d=0,handoff_d2h=0,reference_sha256='b'*64,source_sha256='d'*64)
    p['filter_device']=dict(context_destroyed=True,cleanup_errors=[],ac=0,loop_filters=dict(calls=dict(deblock=1,cdef=1,restoration=1),publication_pending=False,upload_bytes=100,download_bytes=200))
    if score:
        sizes={'16':1,'32':0,'64':0};p['rd_score_device']=dict(calls=1,batches=1,ac_gpu=1,dc_cpu=0,h2d=584,d2h=268,by_size=sizes)
        p['filter_device'].update(ac=1,compact_ac=1,batches=1,compact_batches=1,by_size=sizes,upload_bytes=684,download_bytes=468)
    return r


def window():return dict(resident_window_report=dict(window=2,frames=1,windows=1,context_destroyed=1,reference_reuses=0,h2d=773280,d2h=1000))

class EvidenceTest(unittest.TestCase):
    def test_semantic_signature_ignores_physical_placement(self):
        a=GraphEvidence(Knobs('graph-cpu'));b=GraphEvidence(Knobs('graph-sm70',resident_window=2,direct_handoff=True,gpu_rd_score=True))
        self.assertEqual(a.picture(row()),b.picture(gpu_row(True)));self.assertEqual(b.finish(window())['gpu_ac'],1)
    def test_logical_and_physical_reuse_accounting(self):
        a=GraphEvidence(Knobs('graph-cpu',rd_reuse=True,prediction_reuse=True));a.picture(row())
        c=dict(rd_reuse_report=dict(regions=300,logical_calls=3000,physical_calls=1000,hits=2000,peak_entries=9),prediction_reuse_report=dict(regions=300,integer_hits=2500,subpel_hits=500,peak_entries=9))
        self.assertEqual(a.finish(c)['logical_residual_calls'],3000)
        c['rd_reuse_report']['hits']-=1
        with self.assertRaisesRegex(ValueError,'residual reuse accounting'):a.finish(c)
        c['rd_reuse_report']['hits']+=1;c['prediction_reuse_report']['subpel_hits']-=1
        with self.assertRaisesRegex(ValueError,'prediction reuse accounting'):a.finish(c)
    def test_missing_gpu_and_wrong_score_bytes(self):
        k=Knobs('graph-sm70',resident_window=2,direct_handoff=True,gpu_rd_score=True)
        with self.assertRaisesRegex(ValueError,'score evidence missing'):GraphEvidence(k).picture(gpu_row())
        r=gpu_row(True);r['evidence']['graph_proof']['rd_score_device']['h2d']+=1
        with self.assertRaisesRegex(ValueError,'score accounting'):GraphEvidence(k).picture(r)
    def test_resident_close_and_reference_drift(self):
        k=Knobs('graph-sm70',resident_window=2,direct_handoff=True);a=GraphEvidence(k);a.picture(gpu_row());c=window();c['resident_window_report']['context_destroyed']=0
        with self.assertRaisesRegex(ValueError,'window accounting'):a.finish(c)
        r=gpu_row();r['evidence']['graph_proof']['projection']['handoff']['reference_sha256']='f'*64
        with self.assertRaisesRegex(ValueError,'direct handoff evidence'):GraphEvidence(k).picture(r)
    def test_digest_or_filter_drift(self):
        k=Knobs('graph-cpu');a=GraphEvidence(k);r=row();expected=a.picture(r);r['evidence']['graph_proof']['projection']['projection_sha256']='b'*64
        self.assertNotEqual(expected,GraphEvidence(k).picture(r));r['evidence']['graph_proof']['filters'][1]['input_sha256']='f'*64
        with self.assertRaisesRegex(ValueError,'filter chain identity'):GraphEvidence(k).picture(r)
    def test_filter_window_requires_terminal(self):
        k=Knobs('graph-sm70',filter_window=2);r=row();r['key']=True;r['index']=0;p=r['evidence']['graph_proof'];p['projection']=None;p['filter_window']=dict(window_start=0,window_index=0,terminal=None)
        a=GraphEvidence(k);a.picture(r)
        with self.assertRaisesRegex(ValueError,'unclosed filter window'):a.finish({})
        r=copy.deepcopy(r);r['index']=1;p=r['evidence']['graph_proof'];p['filter_window']['window_index']=1;p['filter_window']['terminal']=dict(context_destroyed=True,cleanup_errors=[],ac=0,loop_filters=dict(calls=dict(deblock=2,cdef=2,restoration=2),chain_frames=2,chain_active=False,publication_pending=False))
        a.picture(r);a.finish({})

if __name__=='__main__':unittest.main()
