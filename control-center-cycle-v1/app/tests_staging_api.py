import json,tempfile,threading,unittest,urllib.request,urllib.error
from pathlib import Path
from unittest.mock import patch
import server,plan_store,staging

DATA={'title':'Documentación','project_id':'none','objective':'Crear guía reproducible','constraints':'Sin acceso a proyectos','acceptance':'Guía verificable','stages':[{'id':'plan','name':'Planificación','inputs':'Objetivo','outputs':'guia','acceptance':'Guía completa','depends_on':[],'role':'planner','instructions':'Redactar una guía independiente y verificable sobre el alcance propuesto.','typed_outputs':[{'name':'guide.md','kind':'markdown'}]}]}
class API(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)
  self.p1=patch.object(plan_store,'PLAN_ROOT',self.path/'plans');self.p2=patch.object(staging,'STAGING_ROOT',self.path/'staging');self.p1.start();self.p2.start()
  self.s=server.http.server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler);self.thread=threading.Thread(target=self.s.serve_forever,daemon=True);self.thread.start();self.base=f'http://127.0.0.1:{self.s.server_port}/{server.TOKEN}'
 def tearDown(self):self.s.shutdown();self.s.server_close();self.thread.join(3);self.p2.stop();self.p1.stop();self.tmp.cleanup()
 def call(self,path,data=None,origin=True):
  headers={'Content-Type':'application/json'}
  if data is not None and origin:headers['Origin']=f'http://127.0.0.1:{self.s.server_port}'
  req=urllib.request.Request(self.base+path,headers=headers,data=json.dumps(data).encode() if data is not None else None)
  try:
   with urllib.request.urlopen(req,timeout=4) as response:return response.status,json.loads(response.read())
  except urllib.error.HTTPError as error:
   try:return error.code,None
   finally:error.close()
 def test_preview_then_explicit_staging(self):
  code,payload=self.call('/api/plans',DATA);self.assertEqual(code,201);ident=payload['plan']['id']
  code,r=self.call(f'/api/plans/{ident}/staging-preview');self.assertEqual(r['report']['status'],'READY_FOR_ISOLATED_STAGING')
  self.assertFalse((self.path/'staging').exists())
  self.assertEqual(self.call(f'/api/plans/{ident}/stage',{'confirm':'INVALID'})[0],400)
  self.assertFalse((self.path/'staging').exists())
  code,created=self.call(f'/api/plans/{ident}/stage',{'confirm':'PREPARAR_SOLO_LECTURA'});self.assertEqual(code,201)
  self.assertTrue(created['staging']['id'].startswith('stg-'))
  self.assertNotIn('path',created['staging'])
  self.assertFalse(created['staging']['execution_authorized'])
  self.assertEqual(len(list((self.path/'staging').iterdir())),1)
 def test_no_origin_and_no_other_methods(self):
  _,payload=self.call('/api/plans',DATA);ident=payload['plan']['id']
  self.assertEqual(self.call(f'/api/plans/{ident}/stage',{'confirm':'PREPARAR_SOLO_LECTURA'},origin=False)[0],403)
  self.assertEqual(self.call('/api/execute',{'confirm':'PREPARAR_SOLO_LECTURA'})[0],404)
 def test_developer_rejected(self):
  d=json.loads(json.dumps(DATA));d['stages'][0]['role']='developer';_,payload=self.call('/api/plans',d);ident=payload['plan']['id']
  self.assertEqual(self.call(f'/api/plans/{ident}/staging-preview')[1]['report']['status'],'BLOCKED')
  self.assertEqual(self.call(f'/api/plans/{ident}/stage',{'confirm':'PREPARAR_SOLO_LECTURA'})[0],400)
  self.assertFalse((self.path/'staging').exists())
if __name__=='__main__':unittest.main(verbosity=2)
