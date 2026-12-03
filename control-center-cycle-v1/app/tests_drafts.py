import json, tempfile, unittest, threading, urllib.request, urllib.error
from pathlib import Path
from unittest.mock import patch
import server
import draft_store as ds

VALID={'title':'Proyecto demo','project_id':'none','objective':'Crear una función pequeña','constraints':'Sin red','acceptance':'Pruebas reproducibles PASS'}
class DraftStorageTests(unittest.TestCase):
 def test_valid_and_persistent(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d)/'drafts'
   record=ds.create_draft(VALID,{'none'},root)
   self.assertEqual(record['status'],'draft')
   self.assertEqual(record['execution_authorized'],False)
   self.assertEqual([s['id'] for s in record['stages']],list(ds.TEMPLATE_STAGES))
   self.assertEqual(len(ds.list_drafts(root)),1)
   self.assertEqual(ds.get_draft(record['id'],root)['objective'],VALID['objective'])
   self.assertEqual((root/(record['id']+'.json')).stat().st_mode & 0o777,0o600)
 def test_invalid_inputs(self):
  cases=[{**VALID,'project_id':'../../ai-lab'}, {**VALID,'title':''}, {**VALID,'objective':'x'*4001}, {**VALID,'execution_authorized':True},{**VALID,'acceptance':'\0bad'}]
  for case in cases:
   with self.subTest(case=case),self.assertRaises(ds.DraftError):ds.validate(case,{'none'})
 def test_symlink_root_blocked(self):
  with tempfile.TemporaryDirectory() as d:
   base=Path(d);real=base/'real';real.mkdir();link=base/'link';link.symlink_to(real)
   with self.assertRaises(ds.DraftError):ds.create_draft(VALID,{'none'},link)
 def test_draft_path_traversal(self):
  with tempfile.TemporaryDirectory() as d:
   with self.assertRaises(ds.DraftError):ds.get_draft('../factory-state',Path(d))
 def test_stable_projects(self):
  with tempfile.TemporaryDirectory() as d:
   repo=Path(d)/'Projects'/'foo';repo.mkdir(parents=True);(repo/'.git').mkdir()
   a=ds.discover_projects(d);b=ds.discover_projects(d)
   self.assertEqual(a,b);self.assertEqual(len(a),2)

class DraftAPITests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory()
  self.patch=patch.object(ds,'DRAFT_ROOT',Path(self.tmp.name)/'drafts');self.patch.start()
  # server imported DRAFT_ROOT only in draft_store module; patch above is sufficient
  self.server=server.http.server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
  self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
  self.base=f'http://127.0.0.1:{self.server.server_port}/{server.TOKEN}'
 def tearDown(self):
  self.server.shutdown();self.server.server_close();self.thread.join(timeout=2);self.patch.stop();self.tmp.cleanup()
 def request(self,method,path,body=None,origin=True,ctype='application/json'):
  headers={'Content-Type':ctype}
  if origin:headers['Origin']=f'http://127.0.0.1:{self.server.server_port}'
  req=urllib.request.Request(self.base+path,data=None if body is None else body,method=method,headers=headers)
  try:
   with urllib.request.urlopen(req,timeout=4) as r:return r.status,json.loads(r.read())
  except urllib.error.HTTPError as e:
   try:return e.code,e.read()
   finally:e.close()
 def test_create_and_list(self):
  code,doc=self.request('POST','/api/drafts',json.dumps(VALID).encode())
  self.assertEqual(code,201,doc)
  code,doc=self.request('GET','/api/drafts');self.assertEqual(code,200)
  self.assertEqual(len(doc['drafts']),1)
  ident=doc['drafts'][0]['id']
  code,doc=self.request('GET','/api/drafts/'+ident)
  self.assertEqual(doc['draft']['objective'],VALID['objective'])
 def test_reject_cross_site_and_bad_content(self):
  payload=json.dumps(VALID).encode()
  self.assertEqual(self.request('POST','/api/drafts',payload,origin=False)[0],403)
  self.assertEqual(self.request('POST','/api/drafts',payload,ctype='text/plain')[0],415)
  self.assertEqual(self.request('POST','/api/state',payload)[0],404)
  self.assertEqual(self.request('POST','/api/drafts',b'{' )[0],400)
 def test_reject_extra_execution_keys(self):
  code,doc=self.request('POST','/api/drafts',json.dumps({**VALID,'execute':True}).encode())
  self.assertEqual(code,400)
  self.assertFalse((Path(self.tmp.name)/'drafts').exists())

if __name__=='__main__':unittest.main(verbosity=2)
