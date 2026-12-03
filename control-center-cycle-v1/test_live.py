import json, tempfile, unittest, sys, os, threading, urllib.request, urllib.error, http.server
from pathlib import Path
HERE=Path(__file__).parent/'app'
sys.path.insert(0,str(HERE))
import queue_read, server
class Tests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
  root=Path(self.tmp.name)/'state';root.mkdir(mode=0o700);(root/'jobs').mkdir(mode=0o700);self.root=root
  self.addCleanup(setattr,queue_read,'ROOT',queue_read.ROOT);self.addCleanup(setattr,queue_read,'RUNTIME',queue_read.RUNTIME)
  queue_read.ROOT=root;queue_read.RUNTIME=Path(self.tmp.name)/'runtime';queue_read.RUNTIME.mkdir(mode=0o700)
  f=root/'jobs/task-1.json';f.write_text(json.dumps({'schema':'nf-queue/1','task':'task-1','status':'accepted','attempts_started':1,'finished_utc':'2026-12-03T11:00:00Z'}));f.chmod(0o600)
  report=root/'task-1-RESULTADO.md';report.write_text('# Aceptado');report.chmod(0o600)
 def test_reads_real_queue_schema(self):
  x=queue_read.read_jobs();self.assertEqual(x['jobs'][0]['state'],'accepted');self.assertTrue(x['jobs'][0]['has_report'])
 def test_reads_report(self):self.assertEqual(queue_read.read_report('task-1')['report'],'# Aceptado')
 def test_denies_traversal(self):
  with self.assertRaises(queue_read.QueueUnavailable):queue_read.read_report('../test')
 def test_denies_symlink_report(self):
  p=self.root/'task-1-RESULTADO.md';p.unlink();p.symlink_to('/etc/passwd')
  with self.assertRaises(queue_read.QueueUnavailable):queue_read.read_report('task-1')
 def test_denies_world_readable_job(self):
  (self.root/'jobs/task-1.json').chmod(0o644)
  self.assertEqual(queue_read.read_jobs()['jobs'],[])
 def test_denies_wrong_schema(self):
  f=self.root/'jobs/task-1.json';x=json.loads(f.read_text());x['schema']='wrong';f.write_text(json.dumps(x));self.assertEqual(queue_read.read_jobs()['jobs'],[])
 def test_http_bound_host_and_token(self):
  srv=http.server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
  thread=threading.Thread(target=srv.serve_forever,daemon=True);thread.start();self.addCleanup(srv.server_close);self.addCleanup(srv.shutdown)
  base=f'http://127.0.0.1:{srv.server_port}/{server.TOKEN}'
  for endpoint in ['/api/queue','/api/queue/report/task-1']:
   data=json.load(urllib.request.urlopen(base+endpoint));self.assertTrue(data['ok'])
  with self.assertRaises(urllib.error.HTTPError):urllib.request.urlopen(base+'/api/queue/report/../../etc/passwd')
  with self.assertRaises(urllib.error.HTTPError):urllib.request.urlopen(f'http://127.0.0.1:{srv.server_port}/api/queue')
if __name__=='__main__':unittest.main(verbosity=2)
