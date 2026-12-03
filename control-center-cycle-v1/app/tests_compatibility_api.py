import json, tempfile,threading,unittest,urllib.request,urllib.error
from pathlib import Path
from unittest.mock import patch
import server,plan_store
DATA={'title':'Plan de pruebas','project_id':'none','objective':'Crear validaciones','constraints':'Sin red','acceptance':'Pruebas PASS','stages':[{'id':'plan','name':'Planificación','inputs':'Objetivo','outputs':'Diseño','acceptance':'Plan consistente','depends_on':[]}]}
class APITests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.p=patch.object(plan_store,'PLAN_ROOT',Path(self.tmp.name)/'plans');self.p.start();self.s=server.http.server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler);self.t=threading.Thread(target=self.s.serve_forever,daemon=True);self.t.start();self.base=f'http://127.0.0.1:{self.s.server_port}/{server.TOKEN}'
 def tearDown(self):self.s.shutdown();self.s.server_close();self.t.join(timeout=3);self.p.stop();self.tmp.cleanup()
 def call(self,path,data=None):
  headers={'Content-Type':'application/json'}
  if data is not None:headers['Origin']=f'http://127.0.0.1:{self.s.server_port}'
  req=urllib.request.Request(self.base+path,headers=headers,data=json.dumps(data).encode() if data is not None else None)
  try:
   with urllib.request.urlopen(req,timeout=5) as res:return res.status,json.loads(res.read())
  except urllib.error.HTTPError as ex:
   try:return ex.code,None
   finally:ex.close()
 def test_report_and_no_writes(self):
  _,record=self.call('/api/plans',DATA);ident=record['plan']['id'];root=Path(self.tmp.name)/'plans';before={p.name:p.read_bytes() for p in root.iterdir()}
  code,payload=self.call('/api/plans/'+ident+'/compatibility');self.assertEqual(code,200)
  self.assertEqual(payload['report']['status'],'NOT_EXECUTABLE');self.assertFalse(payload['report']['workflow_generated']);self.assertEqual({p.name:p.read_bytes() for p in root.iterdir()},before)
 def test_unknown(self):self.assertEqual(self.call('/api/plans/plan-'+'f'*24+'/compatibility')[0],404)
 def test_no_execution(self):self.assertEqual(self.call('/api/execute')[0],404)
if __name__=='__main__':unittest.main(verbosity=2)
