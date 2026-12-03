import http.server, json, threading, unittest, urllib.request, urllib.error
from unittest.mock import patch
from pathlib import Path
import server
class EngineGui(unittest.TestCase):
 def test_direct_fixture_real_engine(self):
  r=server.run_fixture_safely()
  self.assertEqual(r['status'],'COMPLETED_FIXTURE')
  self.assertEqual(r['stages_completed'],2)
  self.assertEqual(r['commits'],['prepare','review'])
  self.assertFalse(r['agent_executed'])
  self.assertFalse(r['production_queue_accessed'])
 def test_zero_based_first_attempt_matches_real_engine(self):
  # The archived V8.6 executor reports attempt=0 on the first attempt.
  r=server.run_fixture_safely()
  self.assertEqual([x['attempt'] for x in r['adapter_calls']],[0,0])
  source=(Path(__file__).parent/'app.js').read_text(encoding='utf-8')
  self.assertIn('item.attempt<0',source)
  self.assertNotIn('item.attempt<1',source)
 def test_no_external_agent(self):
  from integrated_engine import load_engine
  e=load_engine()
  with self.assertRaisesRegex(AssertionError,'EXTERNAL_EXECUTION_PROHIBITED'):e.run_model()
 def test_no_user_plan_in_fixture(self):
  # The fixture builds a fresh plan in a temp dir only, not from shared plan_store defaults.
  from inspect import getsource
  body=getsource(server.run_fixture_safely)
  self.assertIn('TemporaryDirectory',body)
  self.assertNotIn('read_plan(',body)
 def test_post_confirmation_and_origin(self):
  srv=http.server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
  th=threading.Thread(target=srv.serve_forever,daemon=True);th.start()
  uri=f'http://127.0.0.1:{srv.server_port}/{server.TOKEN}/api/engine-fixture'
  def send(confirm,origin=True):
   headers={'Content-Type':'application/json'}
   if origin:headers['Origin']=f'http://127.0.0.1:{srv.server_port}'
   req=urllib.request.Request(uri,data=json.dumps({'confirm':confirm}).encode(),headers=headers,method='POST')
   try:
    with urllib.request.urlopen(req,timeout=12) as res:return res.status,json.load(res)
   except urllib.error.HTTPError as ex:
    with ex:return ex.code,None
  try:
   self.assertEqual(send('wrong')[0],400)
   self.assertEqual(send('SIMULAR_MOTOR_SIN_AGENTES',False)[0],403)
   status,body=send('SIMULAR_MOTOR_SIN_AGENTES')
   self.assertEqual(status,201)
   self.assertEqual(body['report']['status'],'COMPLETED_FIXTURE')
   self.assertNotIn('queue_root',body['report'])
  finally:srv.shutdown();srv.server_close();th.join(timeout=3)
 def test_fixture_visualization_contract(self):
  source=(Path(__file__).parent/'app.js').read_text()
  self.assertIn('function showFixtureFlow(report)',source)
  self.assertIn('const projected=report.adapter_calls.map',source)
  self.assertIn('fixtureFlow=projected',source)
  self.assertIn("openFlow.id='openEngineFlow'",source)
  self.assertIn("n.fixture?'Etapa sintética",source)
  self.assertIn('report.agent_executed!==false',source)
  self.assertIn('report.production_queue_accessed!==false',source)
  self.assertIn('fixtureFlow=null',source)
 def test_no_execution_endpoint(self):
  from inspect import getsource
  source=getsource(server.Handler)
  self.assertNotIn('/api/execute',source)
  self.assertNotIn('execute_queue(',source)
if __name__=='__main__':unittest.main(verbosity=2)
