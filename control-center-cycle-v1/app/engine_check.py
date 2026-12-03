#!/usr/bin/env python3
"""Exercise archived V8.6's ACTUAL execute_queue() using a deterministic injected adapter.
No models, network, systemd or operational queue; all runtime paths are temporary.
"""
import contextlib
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
import sys

SOURCE = Path(__file__).with_name('archived_v86.py')
PIN = '39fd119c78e87410a6e58542e1b8890916038f5bdf95158a0c354a01b75bc68b'

def load_engine():
    assert hashlib.sha256(SOURCE.read_bytes()).hexdigest() == PIN, 'ARCHIVED_SOURCE_HASH_MISMATCH'
    spec=importlib.util.spec_from_file_location('nf_v86_archived_testing', SOURCE)
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    # Strict abort if unexpectedly called: tests cannot use real model, timer or command runners.
    def prohibited(*args, **kwargs):
        raise AssertionError('UNAUTHORIZED_EXTERNAL_EXECUTION')
    for key in ('run_model','binary_path','agent_sandbox_smoke','sandbox_preflight','run_sandbox_tests','timer_is_enabled'):
        setattr(mod,key,prohibited)
    return mod

class Adapter:
    def __init__(self, mode='ok'):
        self.mode=mode; self.calls=[]
    def __call__(self, task, stage, attempt, model, prompt, work):
        self.calls.append((task,stage,attempt))
        if self.mode == 'other':
            return ('other',0,'simulated adapter failure')
        if self.mode == 'missing':
            return ('success',0,'fixture intentionally missing outputs')
        if stage == '01-plan':
            (work/'plan.md').write_text('# Plan\n\nStatic synthetic content, not produced by AI.\n')
        elif stage == '02-write':
            assert (work/'plan.md').is_file(), 'handoff missing'
            (work/'result.json').write_text(json.dumps({'simulated':True,'plan_hash':hashlib.sha256((work/'plan.md').read_bytes()).hexdigest()}))
        return ('success',0,'deterministic fixture')

def create_queue(root):
    task=root/'inbox'/'test-workflow'; task.mkdir(parents=True)
    (task/'brief.txt').write_text('Synthetic offline task. No user data, no agent calls.\n')
    spec={'version':4,'description':'Offline two-stage engine contract verification', 'inputs':['brief.txt'], 'stages':[
        {'id':'01-plan','role':'planner','instructions':'Produce a synthetic Markdown outline with a title.','outputs':[{'name':'plan.md','kind':'markdown'}]},
        {'id':'02-write','role':'writer','instructions':'Produce a synthetic JSON summary of the previous stage.','outputs':[{'name':'result.json','kind':'json'}]}
    ]}
    (task/'workflow.json').write_text(json.dumps(spec, indent=2))
    return task

def run(engine,root,adapter):
    with contextlib.redirect_stdout(io.StringIO()):
        return engine.execute_queue(root=root,adapter=adapter,only_task='test-workflow',scheduled=False)

class EngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.engine=load_engine()
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='nf092-')
        self.root=Path(self.tmp.name)
        self.task=create_queue(self.root)
    def tearDown(self): self.tmp.cleanup()
    def test_real_engine_two_stage_commit(self):
        adapter=Adapter(); self.assertEqual(run(self.engine,self.root,adapter),0)
        self.assertEqual([x[1] for x in adapter.calls],['01-plan','02-write'])
        out=self.root/'factory-results'/'test-workflow'
        self.assertTrue((out/'01-plan'/'.commit.json').is_file())
        self.assertTrue((out/'02-write'/'.commit.json').is_file())
        state=json.loads((self.root/'factory-state.json').read_text())
        self.assertEqual(state['tasks']['test-workflow']['status'],'completed')
        self.assertEqual(len(state['tasks']['test-workflow']['stages']),2)
    def test_resume_skips_committed_work(self):
        self.assertEqual(run(self.engine,self.root,Adapter()),0)
        another=Adapter(); self.assertEqual(run(self.engine,self.root,another),0)
        self.assertEqual(another.calls,[])
    def test_tampered_committed_output_rejected(self):
        self.assertEqual(run(self.engine,self.root,Adapter()),0)
        (self.root/'factory-results'/'test-workflow'/'01-plan'/'plan.md').write_text('# Tampered\n')
        with self.assertRaisesRegex(RuntimeError,'integrity'):
            run(self.engine,self.root,Adapter())
    def test_changed_input_refused_after_commit(self):
        self.assertEqual(run(self.engine,self.root,Adapter()),0)
        (self.task/'brief.txt').write_text('Changed input content\n')
        with self.assertRaisesRegex(RuntimeError,'inputs/config changed'):
            run(self.engine,self.root,Adapter())
    def test_adapter_failure_pauses_and_does_not_commit(self):
        adapter=Adapter('other'); self.assertEqual(run(self.engine,self.root,adapter),2)
        self.assertEqual(len(adapter.calls),1)
        self.assertFalse((self.root/'factory-results'/'test-workflow'/'01-plan').exists())
        state=json.loads((self.root/'factory-state.json').read_text())
        self.assertEqual(state['tasks']['test-workflow']['stages']['01-plan']['status'],'paused_error')
    def test_missing_outputs_rejected(self):
        adapter=Adapter('missing'); self.assertEqual(run(self.engine,self.root,adapter),2)
        self.assertFalse((self.root/'factory-results'/'test-workflow'/'01-plan').exists())
    def test_recover_state_from_valid_commits(self):
        self.assertEqual(run(self.engine,self.root,Adapter()),0)
        state_path=self.root/'factory-state.json'
        state=json.loads(state_path.read_text())
        state['tasks']['test-workflow']['stages'].pop('02-write')
        state_path.write_text(json.dumps(state))
        adapter=Adapter(); self.assertEqual(run(self.engine,self.root,adapter),0)
        self.assertEqual(adapter.calls,[])
        recovered=json.loads(state_path.read_text())
        self.assertTrue(recovered['tasks']['test-workflow']['stages']['02-write']['recovered'])
    def test_review_gate_blocks_nonpassing_verdict(self):
        path=self.task/'workflow.json'; spec=json.loads(path.read_text())
        spec['stages']=[{'id':'01-review','role':'reviewer',
                         'instructions':'Review the synthetic document and report explicit findings.',
                         'outputs':[{'name':'verdict.json','kind':'json'}]}]
        path.write_text(json.dumps(spec))
        class ReviewAdapter:
            calls=0
            def __call__(self,task,stage,attempt,model,prompt,work):
                self.calls+=1
                (work/'verdict.json').write_text(json.dumps({'verdict':'fail','findings':[{'severity':'high','description':'Synthetic defect'}]}))
                return ('success',0,'fixture')
        adapter=ReviewAdapter()
        self.assertEqual(run(self.engine,self.root,adapter),2)
        self.assertEqual(adapter.calls,1)
        state=json.loads((self.root/'factory-state.json').read_text())
        self.assertEqual(state['tasks']['test-workflow']['stages']['01-review']['status'],'blocked_review')
        self.assertFalse((self.root/'factory-results'/'test-workflow'/'01-review').exists())
        self.assertTrue((self.root/'factory-results'/'test-workflow'/'01-review.blocked-review'/'.evidence.json').is_file())
    def test_reject_unsafe_workflow_before_adapter(self):
        workflow=self.task/'workflow.json'; d=json.loads(workflow.read_text());d['stages'][0]['outputs'][0]['name']='../unsafe.md';workflow.write_text(json.dumps(d))
        adapter=Adapter()
        with self.assertRaises(ValueError):run(self.engine,self.root,adapter)
        self.assertEqual(adapter.calls,[])

if __name__=='__main__':
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(EngineTests)
    out=io.StringIO(); result=unittest.TextTestRunner(stream=out,verbosity=2).run(suite)
    report={'schema':'night-factory-engine-092/1','status':'PASS' if result.wasSuccessful() else 'FAIL','tests_run':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),'archived_v86_sha256':PIN,'real_execute_queue_called':True,'agent_executed':False,'v86_live_modified':False,'runtime_root':'temporary_directory_per_test','test_summary':out.getvalue()[-7500:]}
    path=Path(sys.argv[1]) if len(sys.argv)>1 else Path.cwd()/'ENGINE_092_REPORT.json'
    path.write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n')
    print(out.getvalue());print('REPORT:',path)
    sys.exit(0 if result.wasSuccessful() else 1)
