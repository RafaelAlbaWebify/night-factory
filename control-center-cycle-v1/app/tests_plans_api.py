"""Localhost API contract for new V9 plan storage; no agent calls."""
import json,tempfile,unittest,threading,urllib.request,urllib.error
from pathlib import Path
from unittest.mock import patch
import server,plan_store
VALID={'title':'Plan de pruebas','project_id':'none','objective':'Crear validaciones','constraints':'Sin red','acceptance':'Pruebas PASS','stages':[{'id':'plan','name':'Planificación','inputs':'Objetivo','outputs':'Diseño','acceptance':'Plan consistente','depends_on':[]},{'id':'build','name':'Construcción','inputs':'Plan','outputs':'Código','acceptance':'Tests correctos','depends_on':['plan']}]}
class PlanAPITests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.patch=patch.object(plan_store,'PLAN_ROOT',Path(self.tmp.name)/'plans');self.patch.start()
  self.s=server.http.server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
  self.t=threading.Thread(target=self.s.serve_forever,daemon=True);self.t.start()
  self.base=f'http://127.0.0.1:{self.s.server_port}/{server.TOKEN}'
 def tearDown(self):
  self.s.shutdown();self.s.server_close();self.t.join(timeout=3);self.patch.stop();self.tmp.cleanup()
 def call(self,path,body=None,origin=True):
  h={'Content-Type':'application/json'}
  if origin:h['Origin']=f'http://127.0.0.1:{self.s.server_port}'
  req=urllib.request.Request(self.base+path,data=None if body is None else json.dumps(body).encode(),headers=h,method='POST' if body is not None else 'GET')
  try:
   with urllib.request.urlopen(req,timeout=5) as r:return r.status,json.loads(r.read())
  except urllib.error.HTTPError as e:
   try:return e.code,e.read()
   finally:e.close()
 def test_create_load_list(self):
  code,payload=self.call('/api/plans',VALID);self.assertEqual(code,201,payload)
  plan=payload['plan'];self.assertFalse(plan['execution_authorized']);self.assertIsNone(plan['target_queue'])
  code,payload=self.call('/api/plans');self.assertEqual(code,200);self.assertEqual(len(payload['plans']),1)
  code,payload=self.call('/api/plans/'+plan['id']);self.assertEqual(code,200);self.assertEqual(payload['plan']['stages'][1]['depends_on'],['plan'])
 def test_reject_cross_site(self):
  self.assertEqual(self.call('/api/plans',VALID,origin=False)[0],403)
 def test_cannot_execute(self):
  self.assertEqual(self.call('/api/plans',{**VALID,'execute':True})[0],400)
  self.assertEqual(self.call('/api/execute',VALID)[0],404)
 def test_reject_cycle(self):
  p=json.loads(json.dumps(VALID));p['stages'][0]['depends_on']=['build']
  self.assertEqual(self.call('/api/plans',p)[0],400)
  self.assertFalse((Path(self.tmp.name)/'plans').exists())
if __name__=='__main__':unittest.main(verbosity=2)
