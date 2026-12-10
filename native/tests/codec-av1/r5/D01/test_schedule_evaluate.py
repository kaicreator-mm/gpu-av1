"""Actual AV1 output fixtures; graph counters/timing are synthetic contracts."""
import json
import hashlib
import unittest
from pathlib import Path
from schedule_portfolio import inventory, Knobs, bind_candidate
from schedule_evaluate import evaluate, inspect_attempt
from schedule_evidence import GraphEvidence
from stream_output import StreamOutput
import test_stream_output as fixture


class EvaluationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture.StreamTest.setUpClass(); f=fixture.StreamTest
        cls.f=f; cls.scope=dict(head='a'*40,protocol='b'*64,source='c'*64,assets='d'*64,frames=f.n,purpose='calibration')
        cls.manifest=inventory(scope=cls.scope,graph_cpu=True,sm70=False,coexistence=False,host_prefetch=True)
        cls.groups={}
        for ordinal,row in enumerate(cls.manifest['candidates']):
            cid=row['candidate_id'];k=Knobs(**row['knobs']);cls.groups[cid]=[]
            for rep in range(3):
                p=f.root/f'candidate-{ordinal}-{rep}';cls.groups[cid].append(p)
                context=dict(**row['knobs'],source_sha256=cls.scope['source'],schedule=bind_candidate(cls.manifest,cid,scope=cls.scope,knobs=k),
                    encode_timing=dict(wall_ns=100000-ordinal*10000+rep,picture_ns=[1000]*f.n,scope='source ingress through committed output drain; excludes build and verification'))
                s=StreamOutput(p,width=64,height=64,fps=30,frames=f.n,context=context)
                for i,packet,recon,key in f.rows:
                    proj=None if key else dict(regions=300,pool=601,evaluated=600,nonzero_trials=100,waves=300,ready=900,rejects=0,duplicates=20,sse_rejects=20,added=100,consumed=3000,selected=10,selected_nonzero_motion=5,graph_computes=600,graph_commits=300,graph_proofs=900,graph_retired=900,graph_certificates=300,graph_executed_rewrite=0,graph_optimizer_selected_rewrite=0,projection_sha256='a'*64,device=None,handoff=None)
                    h=hashlib.sha256(recon).hexdigest();filters=[dict(stage=stage,input_sha256=h,output_sha256=h) for stage in ('deblock','cdef','restoration')]
                    e=dict(generation=i//4+1,selected_slot=None if key else 0,selected_index=None if key else i-1,refresh_slot=None if key else 0,reference_sha256=None,slots=[i]*8,
                        graph_proof=None if k.route=='cpu' else dict(projection=proj,entropy=dict(symbols=100,payload_bytes=10,payload_sha256='e'*64),filters=filters,filter_device=None))
                    s.append_committed(i,packet,recon,key,evidence=e)
                s.seal(timeout=30)
    @classmethod
    def tearDownClass(cls):fixture.StreamTest.tearDownClass()
    def test_rank_same_work_only(self):
        r=evaluate(self.manifest,self.groups);ids=list(self.groups)
        self.assertEqual(r['families']['legacy-cpu']['advisory_candidate'],ids[0]);self.assertEqual(r['families']['b05-rd']['advisory_candidate'],ids[2]);self.assertIsNone(r['selected_candidate'])
    def test_missing_panel(self):
        groups=dict(self.groups);groups.pop(next(iter(groups)))
        with self.assertRaisesRegex(ValueError,'complete candidate panel'):evaluate(self.manifest,groups)
    def test_duplicate(self):
        groups={k:list(v) for k,v in self.groups.items()};a=next(iter(groups.values()));a[1]=a[0]
        with self.assertRaisesRegex(ValueError,'distinct attempts'):evaluate(self.manifest,groups)
    def test_timing_drift(self):
        p=next(iter(self.groups.values()))[0]/'report.json';old=p.read_bytes()
        try:
            r=json.loads(old);r['context']['encode_timing']['wall_ns']=1;p.write_text(json.dumps(r))
            with self.assertRaisesRegex(ValueError,'timing extent'):inspect_attempt(p.parent,self.manifest)
        finally:p.write_bytes(old)
    def test_artifact_drift(self):
        p=next(iter(self.groups.values()))[0]/'frames.jsonl';old=p.read_bytes()
        try:
            p.write_bytes(old+b'corrupt')
            with self.assertRaisesRegex(ValueError,'artifact drift'):inspect_attempt(p.parent,self.manifest)
        finally:p.write_bytes(old)
    def test_same_family_different_work_hold(self):
        from stream_output import digest_file
        roots=list(self.groups.values())[-1]; originals=[]
        try:
            for root in roots:
                j=root/'frames.jsonl';p=root/'report.json';originals.append((j,j.read_bytes(),p,p.read_bytes()))
                rows=[json.loads(line) for line in j.read_text().splitlines()];rows[1]['evidence']['graph_proof']['projection']['evaluated']=601
                j.write_text(''.join(json.dumps(r)+'\n' for r in rows));r=json.loads(p.read_text());r['ledger_sha256']=digest_file(j);p.write_text(json.dumps(r))
            r=evaluate(self.manifest,self.groups);self.assertEqual(r['families']['b05-rd']['status'],'HOLD_DIFFERENT_WORK');self.assertIsNone(r['families']['b05-rd']['advisory_candidate'])
        finally:
            for j,jb,p,pb in originals:j.write_bytes(jb);p.write_bytes(pb)

if __name__=='__main__':unittest.main()
