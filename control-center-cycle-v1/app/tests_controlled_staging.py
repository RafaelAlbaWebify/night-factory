#!/usr/bin/env python3
import copy,hashlib,json,tempfile,unittest
from pathlib import Path
from plan_store import save_plan,read_plan
from staging import preview,stage
from controlled_inputs import validate_inputs
from draft_store import DraftError
from v86_contract_validator import read_workflow
from acceptance_onepass import BASE

ACCEPT="import unittest\nclass TestCandidate(unittest.TestCase):\n    def test_expected(self):\n        self.assertEqual(4, 2 + 2)\n"
def sample():
 p=copy.deepcopy(BASE)
 st=p['stages'][0]
 st['role']='developer';st['typed_outputs']=[{'name':'app.py','kind':'python'},{'name':'test_app.py','kind':'python'}]
 st['validation']={'test_file':'test_app.py','acceptance_file':'test_accept_app.py'}
 p['input_files']=[{'name':'test_accept_app.py','purpose':'acceptance','content':ACCEPT}]
 return p

class ControlledTests(unittest.TestCase):
 def test_valid_developer_staging(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);plan=save_plan(sample(),{'none'},root/'plans')
   self.assertEqual(plan['schema'],'night-factory-v9-plan/3')
   self.assertEqual(preview(read_plan(plan['id'],root/'plans'))['status'],'READY_FOR_ISOLATED_STAGING')
   response=stage(read_plan(plan['id'],root/'plans'),root/'staging')
   task=Path(response['path'])/'candidate-task'
   spec=read_workflow(task)
   self.assertEqual(spec['stages'][0]['validation']['acceptance_file'],'test_accept_app.py')
   self.assertEqual(spec['stages'][0]['validation']['test_file'],'test_app.py')
   manifest=json.loads((task.parent/'MANIFEST.json').read_text())
   self.assertTrue(all(hashlib.sha256((task/x['name']).read_bytes()).hexdigest()==x['sha256'] for x in manifest['files']))
   self.assertFalse(manifest['execution_authorized']);self.assertFalse(manifest['queue_published'])
 def test_modified_hash_blocks_without_staging(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);plan=save_plan(sample(),{'none'},root/'plans')
   plan['input_files'][0]['content']='tampered'
   report=preview(plan)
   self.assertEqual(report['status'],'BLOCKED')
   self.assertIn('INVALID_INPUTS',[x['code'] for x in report['issues']])
   with self.assertRaises(DraftError):stage(plan,root/'staging')
   self.assertFalse((root/'staging').exists())
 def test_missing_acceptance_blocks(self):
  x=sample();x['input_files']=[]
  with tempfile.TemporaryDirectory() as d:
   r=save_plan(x,{'none'},Path(d)/'plans')
   self.assertEqual(preview(r)['status'],'BLOCKED')
 def test_same_test_file_blocks(self):
  x=sample();x['stages'][0]['validation']['test_file']='test_accept_app.py'
  with tempfile.TemporaryDirectory() as d:
   r=save_plan(x,{'none'},Path(d)/'plans')
   self.assertEqual(preview(r)['status'],'BLOCKED')
 def test_non_python_or_empty_acceptance_blocks(self):
  for v in ('print(1)','not python syntax !!!'):
   x=sample();x['input_files'][0]['content']=v
   with self.assertRaises(DraftError):validate_inputs(x['input_files'])
 def test_path_traversal_and_reserved_block(self):
  for name in ('../test.py','workflow.json','brief.md','test/foo.py'):
   x=sample();x['input_files'][0]['name']=name
   with self.assertRaises(DraftError):validate_inputs(x['input_files'])
 def test_size_bound(self):
  x=sample();x['input_files'][0]['content']=ACCEPT+'#'*25000
  with self.assertRaises(DraftError):validate_inputs(x['input_files'])
 def test_non_developer_validation_blocks(self):
  x=sample();x['stages'][0]['role']='planner'
  with tempfile.TemporaryDirectory() as d:
   with self.assertRaises(DraftError):save_plan(x,{'none'},Path(d)/'plans')
 def test_output_collision_blocks(self):
  x=sample();x['stages'][0]['typed_outputs'].append({'name':'test_accept_app.py','kind':'python'})
  with tempfile.TemporaryDirectory() as d:
   r=save_plan(x,{'none'},Path(d)/'plans')
   self.assertEqual(preview(r)['status'],'BLOCKED')
 def test_old_plan_still_readable(self):
  with tempfile.TemporaryDirectory() as d:
   r=save_plan(BASE,{'none'},Path(d)/'plans')
   self.assertEqual(r['schema'],'night-factory-v9-plan/2')
   self.assertEqual(preview(r)['status'],'READY_FOR_ISOLATED_STAGING')

if __name__=='__main__':unittest.main(verbosity=2)
