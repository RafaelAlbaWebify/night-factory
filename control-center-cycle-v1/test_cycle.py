import datetime as dt, json, os, sys, tempfile, threading, unittest, http.server, urllib.request, urllib.error
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).parent
sys.path.insert(0,str(HERE/'app'))
import queue_publish as q, server

class FakeResult:
 def __init__(self,code=0):self.returncode=code

class Cycle(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
  self.download=self.root/'Downloads';self.download.mkdir()
  self.candidate=self.download/'bundle'/'task';self.candidate.mkdir(parents=True)
  spec={'version':4,'inputs':['brief.txt','test_acceptance.py'],'stages':[{'role':'developer','validation':{'acceptance_file':'test_acceptance.py'}},{'role':'reviewer','outputs':[{'name':'review.md','kind':'markdown'},{'name':'verdict.json','kind':'json'}]}]}
  (self.candidate/'workflow.json').write_text(json.dumps(spec));(self.candidate/'brief.txt').write_text('Example');(self.candidate/'test_acceptance.py').write_text('assert True')
  self.old=q.DOWNLOADS;q.DOWNLOADS=self.download
  self.payload={'candidate':'bundle/task','task':'example-001','not_before':(dt.datetime.now(dt.timezone.utc)+dt.timedelta(hours=1)).isoformat(),'confirmation':q.MARKER}
 def tearDown(self):q.DOWNLOADS=self.old;self.tmp.cleanup()
 def test_candidate_discovery(self):self.assertIn(self.payload['candidate'],{v['id'] for v in q.candidates()})
 def test_source_symlink_rejected(self):
  (self.candidate/'brief.txt').unlink();(self.candidate/'brief.txt').symlink_to('/etc/passwd');self.assertEqual(q.candidates(),[])
 def test_acceptance_required(self):
  obj=json.loads((self.candidate/'workflow.json').read_text());obj['stages'][0].pop('validation');(self.candidate/'workflow.json').write_text(json.dumps(obj));self.assertEqual(q.candidates(),[])
 def test_requires_explicit_consent(self):
  data=dict(self.payload,confirmation='');
  with self.assertRaisesRegex(q.PublishError,'AUTORIZACION'):q.submit_job(data)
 def test_rejects_task_path(self):
  with self.assertRaisesRegex(q.PublishError,'IDENTIFICADOR'):q.submit_job(dict(self.payload,task='../escape'))
 def test_naive_date_and_past(self):
  for date in ('2026-12-03T11:00:00','2020-01-01T10:00:00+00:00'):
   with self.assertRaises(q.PublishError):q.submit_job(dict(self.payload,not_before=date))
 def test_real_cli_args_but_no_agent(self):
  calls=[]
  def fake(parts):calls.append(parts);return FakeResult()
  with patch.object(q,'run_queue',side_effect=fake):r=q.submit_job(self.payload)
  self.assertEqual(r['status'],'queued');self.assertEqual(len(calls),1)
  self.assertEqual(calls[0][:2],['submit','--task']);self.assertIn('--authorize-real',calls[0]);self.assertNotIn('run-due',calls[0])
 def test_duplicate_failure_no_retries(self):
  with patch.object(q,'run_queue',return_value=FakeResult(2)) as mock:
   with self.assertRaisesRegex(q.PublishError,'RECHAZO'):q.submit_job(self.payload)
   self.assertEqual(mock.call_count,1)
 def test_http_origin_and_publish(self):
  with patch.object(q,'run_queue',return_value=FakeResult()) as mock:
   httpd=http.server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
   th=threading.Thread(target=httpd.serve_forever,daemon=True);th.start()
   base=f'http://127.0.0.1:{httpd.server_port}'
   try:
    def fetch(url,method='GET',origin=None):
     headers={'Content-Type':'application/json'}
     if origin is not None:headers['Origin']=origin
     request=urllib.request.Request(base+'/'+server.TOKEN+url,data=json.dumps(self.payload).encode() if method=='POST' else None,headers=headers,method=method)
     return urllib.request.urlopen(request,timeout=3)
    self.assertEqual(json.load(fetch('/api/queue/candidates'))['candidates'][0]['id'],'bundle/task')
    with self.assertRaises(urllib.error.HTTPError) as err:fetch('/api/queue/submit','POST',origin='http://attacker.invalid')
    self.assertEqual(err.exception.code,403);self.assertEqual(mock.call_count,0)
    self.assertEqual(json.load(fetch('/api/queue/submit','POST',origin=base))['status'],'queued');self.assertEqual(mock.call_count,1)
   finally:httpd.shutdown();httpd.server_close();th.join()

if __name__=='__main__':unittest.main(verbosity=2)
