import json, tempfile, unittest, hashlib
from pathlib import Path
from unittest.mock import patch
import staging,server,plan_store
from draft_store import DraftError
from v86_contract_validator import read_workflow


def plan(role='planner', stages=1):
 return {'schema':'night-factory-v9-plan/2','id':'plan-'+'1'*24,'title':'Tarea de documentación','objective':'Crear una guía de instalación verificable','constraints':'No utilizar red ni repositorios reales','acceptance':'Guía reproducible y completa','execution_authorized':False,'target_queue':None,
 'stages':[{'id':'step-'+str(i+1),'role':role,'instructions':'Crear documentación verificable con un título y comprobaciones completas.','typed_outputs':[{'name':f'guide{i}.md','kind':'markdown'}], 'depends_on':[] if i==0 else ['step-'+str(i)]} for i in range(stages)]}

class StageTests(unittest.TestCase):
 def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)/'staging'
 def tearDown(self):self.tmp.cleanup()
 def test_valid_materialization_matches_v86_validator(self):
  p=plan(stages=2);v=staging.preview(p);self.assertEqual(v['status'],'READY_FOR_ISOLATED_STAGING')
  result=staging.stage(p,self.root);self.assertFalse(result['execution_authorized']);self.assertFalse(result['queue_published'])
  folder=Path(result['path'])/'candidate-task';actual=read_workflow(folder)
  self.assertEqual(actual['version'],4);self.assertEqual(len(actual['stages']),2)
  manifest=json.loads((folder.parent/'MANIFEST.json').read_text());self.assertEqual(manifest['status'],'STAGED_NOT_EXECUTABLE')
  for rec in manifest['files']:self.assertEqual(rec['sha256'],hashlib.sha256((folder/rec['name']).read_bytes()).hexdigest())
 def test_developer_blocked_and_no_directory(self):
  p=plan('developer');self.assertIn('INDEPENDENT_ACCEPTANCE_REQUIRED',[i['code'] for i in staging.preview(p)['issues']])
  with self.assertRaises(DraftError):staging.stage(p,self.root)
  self.assertFalse(self.root.exists())
 def test_twelve_stages_blocked(self):self.assertEqual(staging.preview(plan(stages=12))['status'],'BLOCKED')
 def test_cyclic_or_skipped_dependencies_blocked(self):
  p=plan(stages=3);p['stages'][2]['depends_on']=['step-1'];self.assertIn('NONSEQUENTIAL_DEPENDENCY',[i['code'] for i in staging.preview(p)['issues']])
 def test_existing_outputs_collision_blocked(self):
  p=plan(stages=2);p['stages'][1]['typed_outputs'][0]['name']='guide0.md';self.assertEqual(staging.preview(p)['status'],'BLOCKED')
 def test_safe_filename_limit(self):
  p=plan();p['stages'][0]['typed_outputs'][0]['name']='x'*90+'.md';self.assertEqual(staging.preview(p)['status'],'BLOCKED')
 def test_unauthorized_plan_rejected(self):
  p=plan();p['execution_authorized']=True
  with self.assertRaises(ValueError):staging.preview(p)
 def test_symlink_root_blocked(self):
  target=Path(self.tmp.name)/'target';target.mkdir();self.root.symlink_to(target,target_is_directory=True)
  with self.assertRaises(DraftError):staging.stage(plan(),self.root)
 def test_no_v86_queue_paths_in_code(self):
  code=Path(staging.__file__).read_text();self.assertNotIn('night-queue',code)
 def test_report_contains_no_instructions(self):
  r=staging.preview(plan());self.assertNotIn('Crear documentación',json.dumps(r,ensure_ascii=False))

if __name__=='__main__':unittest.main(verbosity=2)
