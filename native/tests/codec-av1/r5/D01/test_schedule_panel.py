import copy,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from schedule_portfolio import inventory,digest
from schedule_panel import plan_panel,bind_plan,command,run_panel
from stream_output import digest_file

class PanelTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve()
        self.source=self.root/'source.yuv';self.source.write_bytes(bytes(2*368640))
        self.assets={'cpu':{'native':'a'*64,'graph':None}}
        self.scope=dict(head='a'*40,protocol='b'*64,source=digest_file(self.source),assets=digest(self.assets),frames=2,purpose='calibration')
        self.m=inventory(scope=self.scope,graph_cpu=True,sm70=True,coexistence=True,host_prefetch=True,region_cache=True,rd_reuse=True,fast_projection=True,prediction_reuse=True,resident_score=True)
    def test_complete_order(self):
        p=plan_panel(self.m);self.assertEqual(len(p['steps']),48);self.assertEqual(p,plan_panel(self.m))
        ids=[r['candidate_id'] for r in self.m['candidates']];self.assertEqual([s['candidate_id'] for s in p['steps'][:16]],ids)
        self.assertEqual([s['candidate_id'] for s in p['steps'][16:32]],ids[::-1]);self.assertEqual([s['candidate_id'] for s in p['steps'][32:]],ids[8:]+ids[:8])
        self.assertEqual(len({s['attempt_id'] for s in p['steps']}),48);self.assertFalse(p['formal_authority'])
    def test_budget_and_order_refusal(self):
        with self.assertRaisesRegex(ValueError,'complete panel budget'):plan_panel(self.m,max_attempts=47)
        p=plan_panel(self.m);p['steps'][0],p['steps'][1]=p['steps'][1],p['steps'][0]
        with self.assertRaisesRegex(ValueError,'panel order drift'):bind_plan(self.m,p)
    def test_command_binding(self):
        p=plan_panel(self.m);s=p['steps'][15];out=self.root/s['attempt_id'];runner=self.root/'native/tests/codec-av1/r5/D01/continuous_cpu.py';runner.parent.mkdir(parents=True);runner.touch()
        mf=self.root/'manifest.json';af=self.root/'assets.json';mf.write_text(json.dumps(self.m));af.write_text(json.dumps(self.assets))
        args=dict(repo=self.root,source=self.source,build=self.root/'build',assets=self.root/'assets',control=self.root/'control',filter_cubin=self.root/'filter',region_session=self.root/'region',resident_window=self.root/'resident',manifest_file=mf,assets_file=af,out=out,timeout=60)
        cmd=command(self.m,p,s,**args);self.assertIn('--gpu-rd-score',cmd);self.assertIn('--resident-window-lib',cmd);self.assertIn('--region-session-lib',cmd);self.assertEqual(cmd[cmd.index('--out')+1],str(out))
        out.mkdir()
        with self.assertRaisesRegex(ValueError,'exclusive attempt directory'):command(self.m,p,s,**args)
        out.rmdir();self.source.write_bytes(bytes([1])*2*368640)
        with self.assertRaisesRegex(ValueError,'source drift'):command(self.m,p,s,**args)
    def test_fail_stops_no_retry(self):
        p=plan_panel(self.m);seen=[];root=self.root/'panel'
        def admit(s):seen.append(s['attempt_id'])
        def cmd(s,out):return ['runner','--out',str(out)]
        with self.assertRaisesRegex(ValueError,'panel stopped'):run_panel(self.m,p,root=root,admit=admit,invoke=lambda c,f:7,command_for=cmd)
        self.assertEqual(seen,[p['steps'][0]['attempt_id']]);self.assertEqual(len(list(root.glob('*.exit.json'))),1);self.assertFalse((root/'panel-result.json').exists())
        with self.assertRaises(FileExistsError):run_panel(self.m,p,root=root,admit=admit,invoke=lambda c,f:0,command_for=cmd)
    def test_complete_panel_calls_existing_evaluator(self):
        m=inventory(scope=self.scope,graph_cpu=False,sm70=False,coexistence=False,host_prefetch=False);p=plan_panel(m);root=self.root/'panel';seen=[]
        with patch('schedule_panel.inspect_attempt',return_value={'candidate_id':m['candidates'][0]['candidate_id']}),patch('schedule_panel.evaluate',return_value={'selected_candidate':None}) as ev:
            r=run_panel(m,p,root=root,admit=lambda s:seen.append(s['attempt_id']),invoke=lambda c,f:0,command_for=lambda s,o:['runner','--out',str(o)])
        self.assertEqual(seen,[s['attempt_id'] for s in p['steps']]);self.assertEqual(len(list(root.glob('*.receipt.json'))),3);self.assertIsNone(r['selected_candidate']);self.assertEqual(len(next(iter(ev.call_args.args[1].values()))),3)
    def test_admission_failure_no_attempt(self):
        p=plan_panel(self.m);root=self.root/'panel'
        def refuse(s):raise RuntimeError('lease busy')
        with self.assertRaisesRegex(RuntimeError,'lease busy'):run_panel(self.m,p,root=root,admit=refuse,invoke=lambda *_:self.fail('dispatched'),command_for=lambda s,o:['runner','--out',str(o)])
        self.assertFalse(list(root.glob('*.started.json')))
if __name__=='__main__':unittest.main()
