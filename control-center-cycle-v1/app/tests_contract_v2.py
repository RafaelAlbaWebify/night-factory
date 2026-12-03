import tempfile,unittest,json
from pathlib import Path
from plan_store import save_plan,read_plan,validate_plan
from compatibility import assess
from draft_store import DraftError

BASE={'title':'Trabajo de prueba','project_id':'none','objective':'Crear una mejora pequeña y verificable','constraints':'No publicar cambios ni instalar dependencias','acceptance':'Todos los criterios verificables deben cumplirse','stages':[{'id':'plan','name':'Planificación','inputs':'Objetivos','outputs':'Resumen','acceptance':'Revisión','depends_on':[],'role':'planner','instructions':'Preparar un plan de trabajo acotado y revisable.','typed_outputs':[{'name':'plan.md','kind':'markdown'}]}]}
class ContractV2Tests(unittest.TestCase):
 def test_roundtrip_v2(self):
  with tempfile.TemporaryDirectory() as d:
   x=save_plan(BASE,{'none'},Path(d));self.assertEqual(x['schema'],'night-factory-v9-plan/2');self.assertEqual(read_plan(x['id'],Path(d))['stages'][0]['role'],'planner');self.assertEqual(x['execution_authorized'],False)
 def test_advisory_only(self):
  with tempfile.TemporaryDirectory() as d:
   x=save_plan(BASE,{'none'},Path(d));report=assess(x);self.assertEqual(report['status'],'NOT_EXECUTABLE');self.assertFalse(report['workflow_generated']);self.assertFalse(any(i['code']=='ROLE_UNMAPPED' for i in report['issues']))
 def test_reject_incorrect_extension(self):
  x=json.loads(json.dumps(BASE));x['stages'][0]['typed_outputs']=[{'name':'bad.txt','kind':'python'}]
  with self.assertRaises(DraftError):validate_plan(x,{'none'})
 def test_reject_path_and_reserved(self):
  for name in ('../secret.py','validation.json','workflow.json','/tmp/data.py'):
   x=json.loads(json.dumps(BASE));x['stages'][0]['typed_outputs']=[{'name':name,'kind':'text'}]
   with self.subTest(name=name),self.assertRaises(DraftError):validate_plan(x,{'none'})
 def test_reject_bad_role_and_too_many_outputs(self):
  for val in ('root','executor','developer;sudo'):
   x=json.loads(json.dumps(BASE));x['stages'][0]['role']=val
   with self.subTest(val=val),self.assertRaises(DraftError):validate_plan(x,{'none'})
  x=json.loads(json.dumps(BASE));x['stages'][0]['typed_outputs']=[{'name':f'f{i}.txt','kind':'text'} for i in range(9)]
  with self.assertRaises(DraftError):validate_plan(x,{'none'})
 def test_old_schema_is_readable(self):
  with tempfile.TemporaryDirectory() as d:
   x=save_plan(BASE,{'none'},Path(d));p=Path(d)/(x['id']+'.json');x['schema']='night-factory-v9-plan/1';x['stages'][0].pop('role');x['stages'][0].pop('instructions');x['stages'][0].pop('typed_outputs');p.write_text(json.dumps(x));y=read_plan(x['id'],Path(d));self.assertEqual(y['schema'],'night-factory-v9-plan/1');self.assertEqual(assess(y)['status'],'NOT_EXECUTABLE')
 def test_duplicate_outputs_reported(self):
  x=json.loads(json.dumps(BASE));x['stages'].append({'id':'build','name':'Construcción','inputs':'Plan','outputs':'Salida','acceptance':'Verificación','depends_on':['plan'],'role':'writer','instructions':'Redactar un resultado acotado y revisable por el usuario.','typed_outputs':[{'name':'plan.md','kind':'markdown'}]})
  with tempfile.TemporaryDirectory() as d:
   report=assess(save_plan(x,{'none'},Path(d)))
   self.assertIn('OUTPUT_COLLISION',[i['code'] for i in report['issues']])
 def test_no_execution_endpoints(self):
  from server import Handler
  self.assertNotIn('execute',Handler.do_POST.__code__.co_consts)
if __name__=='__main__':unittest.main(verbosity=2)
