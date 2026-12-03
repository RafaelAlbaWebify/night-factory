import unittest, tempfile, pathlib, os, json
from plan_store import validate_plan, save_plan, read_plan, list_plans
from draft_store import DraftError
BASE={'title':'Tarea de prueba','project_id':'none','objective':'Mejorar módulo','constraints':'Sin red','acceptance':'Pruebas PASS','stages':[{'id':'plan','name':'Plan','inputs':'Objetivo','outputs':'Diseño','acceptance':'Plan consistente','depends_on':[]},{'id':'build','name':'Build','inputs':'Plan','outputs':'Código','acceptance':'Tests correctos','depends_on':['plan']}]}
class Plans(unittest.TestCase):
 def test_valid(self):self.assertEqual(len(validate_plan(BASE,{'none'})['stages']),2)
 def test_cycle(self):
  p=json.loads(json.dumps(BASE));p['stages'][0]['depends_on']=['build'];
  with self.assertRaises(DraftError):validate_plan(p,{'none'})
 def test_future_dependency(self):
  p=json.loads(json.dumps(BASE));p['stages'][0]['depends_on']=['build'];p['stages'][1]['depends_on']=[]
  with self.assertRaises(DraftError):validate_plan(p,{'none'})
 def test_missing_dependency(self):
  p=json.loads(json.dumps(BASE));p['stages'][1]['depends_on']=['ghost']
  with self.assertRaises(DraftError):validate_plan(p,{'none'})
 def test_duplicate(self):
  p=json.loads(json.dumps(BASE));p['stages'][1]['id']='plan'
  with self.assertRaises(DraftError):validate_plan(p,{'none'})
 def test_excess(self):
  p=json.loads(json.dumps(BASE));p['stages']*=7
  with self.assertRaises(DraftError):validate_plan(p,{'none'})
 def test_unknown_project(self):
  p=dict(BASE);p['project_id']='bad'
  with self.assertRaises(DraftError):validate_plan(p,{'none'})
 def test_persistence(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d)/'plans';x=save_plan(BASE,{'none'},root)
   self.assertEqual(read_plan(x['id'],root)['title'],BASE['title']);self.assertEqual(len(list_plans(root)),1)
   self.assertFalse(x['execution_authorized']);self.assertIsNone(x['target_queue']);self.assertEqual(root.joinpath(x['id']+'.json').stat().st_mode & 0o777,0o600)
 def test_invalid_path(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d)/'plans';root.symlink_to(d)
   with self.assertRaises(DraftError):save_plan(BASE,{'none'},root)
 def test_path_escape(self):
  with tempfile.TemporaryDirectory() as d:
   with self.assertRaises(DraftError):read_plan('../bad',pathlib.Path(d))
 def test_immutable(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d)/'plans';a=save_plan(BASE,{'none'},root);b=save_plan(BASE,{'none'},root)
   self.assertNotEqual(a['id'],b['id']);self.assertEqual(len(list_plans(root)),2)
if __name__=='__main__':unittest.main()
