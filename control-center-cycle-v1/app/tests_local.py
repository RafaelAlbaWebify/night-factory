#!/usr/bin/env python3
import json, tempfile, unittest, threading, urllib.request, os
from pathlib import Path
from unittest.mock import patch
import server
from secure_source import read_projection
from projection_core import InvalidSnapshot

class LocalServerTests(unittest.TestCase):
 def setUp(self):
  self.server=server.http.server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
  self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
  self.url=f'http://127.0.0.1:{self.server.server_port}/{server.TOKEN}'
 def tearDown(self):
  self.server.shutdown();self.server.server_close();self.thread.join(timeout=2)
 def get(self,path):
  with urllib.request.urlopen(self.url+path,timeout=3) as response:return response, response.read()
 def test_no_arbitrary_paths(self):
  for path in ('/server.py','/../../server.py','/factory-state.json'):
   with self.subTest(path=path):
    with self.assertRaises(urllib.error.HTTPError) as cx:self.get(path)
    self.assertEqual(cx.exception.code,404)
 def test_no_raw_state_response(self):
  obj={'schema':'night-factory-v9-projection/1','tasks':[],'snapshot':{'mode':'installed_read_only'}}
  with patch.object(server,'read_projection',return_value=obj):
   _,body=self.get('/api/state'); self.assertEqual(json.loads(body)['data'],obj)
 def test_missing_source_is_reported(self):
  with patch.object(server,'read_projection',side_effect=InvalidSnapshot('STATE_MISSING')):
   _,body=self.get('/api/state');self.assertEqual(json.loads(body)['error'],'STATE_MISSING')
 def test_root_security_headers(self):
  response,data=self.get('/');self.assertIn(b'Night Factory',data)
  self.assertEqual(response.headers['Cache-Control'],'no-store')
  self.assertIn("connect-src 'self'",response.headers['Content-Security-Policy'])
 def test_wrong_host_denied(self):
  req=urllib.request.Request(self.url+'/',headers={'Host':'evil.example'})
  with self.assertRaises(urllib.error.HTTPError) as cx:urllib.request.urlopen(req,timeout=3)
  self.assertEqual(cx.exception.code,403)

class SecureSourceTests(unittest.TestCase):
 def test_projection_redacts(self):
  with tempfile.TemporaryDirectory() as d:
   f=Path(d)/'state.json'
   f.write_text(json.dumps({'version':2,'tasks':{'03-software-factory':{'stages':{'01-plan':{'status':'completed','attempts':[{'secret':'TOPSECRET','reason':'NO'}]}}}},'model_cooldowns':{}}))
   projection=read_projection(f)
   serialized=json.dumps(projection)
   self.assertNotIn('TOPSECRET',serialized)
   self.assertNotIn('reason',serialized)
   self.assertEqual(projection['tasks'][0]['stages'][0]['attempt_count'],1)
 def test_reject_symlink(self):
  with tempfile.TemporaryDirectory() as d:
   orig=Path(d)/'real.json';orig.write_text('{}')
   link=Path(d)/'link.json';link.symlink_to(orig)
   with self.assertRaises(InvalidSnapshot):read_projection(link)
 def test_reject_large_file(self):
  with tempfile.TemporaryDirectory() as d:
   f=Path(d)/'state.json';f.write_bytes(b'0'*2_000_001)
   with self.assertRaises(InvalidSnapshot):read_projection(f)
if __name__=='__main__':unittest.main(verbosity=2)
