import unittest
from compatibility import assess

def plan(n=2):
 return {'schema':'night-factory-v9-plan/1','id':'plan-abcdef012345abcdef012345','execution_authorized':False,'target_queue':None,'project_id':'none','stages':[{'id':f'step-{i}', 'depends_on':[f'step-{i-1}'] if i else []} for i in range(n)]}
class CompatibilityTests(unittest.TestCase):
 def test_no_executable_workflow(self):
  report=assess(plan());self.assertEqual(report['status'],'NOT_EXECUTABLE');self.assertFalse(report['workflow_generated']);self.assertFalse(report['execution_authorized']);self.assertTrue(report['advisory_only'])
 def test_limit(self):self.assertIn('STAGE_LIMIT',{i['code'] for i in assess(plan(9))['issues']})
 def test_no_limit_for_eight(self):self.assertNotIn('STAGE_LIMIT',{i['code'] for i in assess(plan(8))['issues']})
 def test_missing_inputs_and_roles(self):
  codes={i['code'] for i in assess(plan())['issues']};self.assertIn('INPUT_FILES_MISSING',codes);self.assertIn('ROLE_UNMAPPED',codes);self.assertIn('OUTPUT_CONTRACT_MISSING',codes)
 def test_unassigned_project(self):self.assertIn('PROJECT_UNASSIGNED',{i['code'] for i in assess(plan())['issues']})
 def test_assigned_project(self):
  p=plan();p['project_id']='repo-abcd';self.assertNotIn('PROJECT_UNASSIGNED',{i['code'] for i in assess(p)['issues']})
 def test_deny_approval(self):
  p=plan();p['execution_authorized']=True
  with self.assertRaises(ValueError):assess(p)
 def test_deny_queue(self):
  p=plan();p['target_queue']='inbox'
  with self.assertRaises(ValueError):assess(p)
 def test_duplicate(self):
  p=plan();p['stages'][1]['id']=p['stages'][0]['id']
  with self.assertRaises(ValueError):assess(p)
 def test_fanin(self):
  p=plan(3);p['stages'][2]['depends_on']=['step-0','step-1'];self.assertIn('DEPENDENCY_FANIN',{i['code'] for i in assess(p)['issues']})
if __name__=='__main__':unittest.main(verbosity=2)
