"""Exercise the actual V8.6 engine, runtime and queue offline.
Only model I/O and sandbox test execution are substituted, never commit checks.
"""
import contextlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import workflow_cli as rt
import reconcile
import nf_queue as q

class RuntimeIntegration(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        base=Path(self.temp.name)
        self.data=base/'runtime';self.data.mkdir(mode=0o700)
        self.queue=base/'queue';self.queue.mkdir(mode=0o700)
        self.task='sample'
        src=self.data/'inbox'/self.task;src.mkdir(parents=True)
        (src/'test_acceptance.py').write_text('import unittest\n')
        spec={'version':4,'description':'Offline integration fixture',
              'inputs':['test_acceptance.py'],
              'stages':[{'id':'dev','role':'developer','instructions':'Write module and unit tests as directed.',
                         'outputs':[{'name':'module.py','kind':'python'},{'name':'test_generated.py','kind':'python'}],
                         'validation':{'runner':'unittest','test_file':'test_generated.py','acceptance_file':'test_acceptance.py'}},
                        {'id':'review','role':'reviewer','instructions':'Review module and produce both artifacts.',
                         'outputs':[{'name':'review.md','kind':'markdown'},{'name':'verdict.json','kind':'json'}]}]}
        (src/'workflow.json').write_text(json.dumps(spec))
        self.job=q.jobfile(self.queue,self.task)
        q.atomic_json(self.job,dict(schema='nf-queue/1',task=self.task,authorized=True,status='queued',
                       attempts_started=0,not_before=q.now().isoformat()))
        self.calls=[]
        self.time_out=True
        self.verdict={'task':self.task,'verdict':'pass','findings':[]}
        stack=contextlib.ExitStack()
        self.addCleanup(stack.close)
        for obj,name,value in [(rt,'DEFAULT_ROOT',self.data),(rt.v,'binary_path',lambda:None),
                               (rt.v,'sandbox_preflight',lambda:(True,'simulated')),
                               (rt.v,'egress_gateway',lambda:contextlib.nullcontext(None)),
                               (rt.v,'agent_command',self.command),
                               (rt.tools,'supervised_run',self.model),
                               (rt.v,'run_sandbox_tests',lambda *a:dict(status='passed',test_count=1))]:
            stack.enter_context(patch.object(obj,name,value))

    def command(self,binary,work,model,prompt,gateway_dir):
        self.work=work
        self.role='dev' if 'ROLE: developer.' in prompt else 'review'
        return ['fixture','run']

    def model(self,*args,**kwargs):
        self.calls.append(self.role)
        event=json.dumps({'type':'tool_use','part':{'type':'tool','state':{'status':'completed'}}})
        watch={'stop_reason':None}
        if self.role=='dev':
            (self.work/'module.py').write_text('def f(): return 1\n')
            (self.work/'test_generated.py').write_text('import unittest\n')
        elif self.time_out:
            return 124,900,event,len(event),{'stop_reason':'OBSERVABLE_IDLE_LIMIT'}
        else:
            (self.work/'review.md').write_text('# Review\nFixture review.\n')
            (self.work/'verdict.json').write_text(json.dumps(self.verdict))
        return 0,1,event,len(event),watch

    def workflow(self,parts,timeout=None):
        task=parts[parts.index('--task')+1]
        if parts[0]=='run':
            rc=rt.run(self.data,task,True)
        else:
            try:rc=0 if all(x=='completed' for x in rt.check_state(self.data,task).values()) else 2
            except rt.Refuse:rc=2
        return SimpleNamespace(returncode=rc)

    def test_recover_preserves_developer(self):
        self.assertEqual(q.run_due(self.queue,self.workflow),2)
        self.assertEqual(self.calls,['dev','review'])
        self.assertEqual(rt.check_state(self.data,self.task),{'dev':'completed','review':'paused_error'})
        output=self.data/'factory-results'/self.task/'dev'
        original={p.name:p.read_bytes() for p in output.iterdir()}
        self.assertEqual(q.load(self.job)['status'],'needs_review')
        self.assertEqual(q.run_due(self.queue,self.workflow),0)
        self.assertEqual(self.calls,['dev','review'])
        (self.data/'.factory.lock').chmod(0o644)
        q.recover_review(self.queue,self.task,True)
        self.assertEqual((self.data/'.factory.lock').stat().st_mode & 0o777,0o600)
        self.time_out=False
        self.assertEqual(q.run_due(self.queue,self.workflow),0)
        self.assertEqual(self.calls,['dev','review','review'])
        self.assertEqual(q.load(self.job)['status'],'accepted')
        self.assertEqual(q.load(self.job)['attempts_started'],2)
        self.assertEqual(original,{p.name:p.read_bytes() for p in output.iterdir()})
        self.assertTrue((self.data/'.recovery-sample/claim.json').is_file())
        self.assertEqual(rt.check_state(self.data,self.task),{'dev':'completed','review':'completed'})

    def test_false_pass_rejected(self):
        self.time_out=False
        self.verdict['task']='wrong-task'
        self.assertEqual(q.run_due(self.queue,self.workflow),2)
        report=json.loads((self.data/'sample-acceptance.json').read_text())
        self.assertEqual(report['engine_exit_code'],0)
        self.assertEqual(report['status'],'FAIL')
        self.assertEqual(report['verify_error'],'REVIEW_NOT_ACCEPTED')
        self.assertEqual(q.load(self.job)['status'],'needs_review')

    def test_reconcile_existing_commit(self):
        self.time_out=False
        self.assertEqual(q.run_due(self.queue,self.workflow),0)
        original=q.load(self.job)
        original.update(status='needs_review',verify_returncode=2)
        q.atomic_json(self.job,original)
        before=list(self.calls)
        reconcile.reconcile(self.data,self.queue,self.task)
        self.assertEqual(self.calls,before)
        self.assertEqual(q.load(self.job)['status'],'accepted')
        self.assertEqual(self.job.stat().st_mode & 0o777,0o600)

if __name__=='__main__':unittest.main(verbosity=2)
