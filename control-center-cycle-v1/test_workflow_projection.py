import json, tempfile, unittest, sys, hashlib
from datetime import datetime, timezone, timedelta
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).parent/'app'))
import queue_read as q
real_timer_status=q.timer_status

class Projection(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
  self.root=Path(self.tmp.name);self.runtime=self.root/'runtime';self.runtime.mkdir(mode=0o700)
  self.queue=self.root/'state';self.queue.mkdir(mode=0o700);(self.queue/'jobs').mkdir(mode=0o700)
  for name,value in [('ROOT',self.queue),('RUNTIME',self.runtime)]:
   p=patch.object(q,name,value);p.start();self.addCleanup(p.stop)
  timer=patch.object(q,'timer_status',return_value={'state':'unknown','next_utc':None});timer.start();self.addCleanup(timer.stop)
  self.task='sample-task';self.job={'schema':'nf-queue/1','task':self.task,'status':'running','attempts_started':1,'authorized':True,'runtime':'workflow-v1'}
  self.write(self.queue,'jobs/sample-task.json',self.job)
  self.spec={'version':4,'stages':[{'id':'dev','role':'developer','instructions':'PRIVATE'},{'id':'review','role':'reviewer'}]};self.signature='a'*64
  self.write(self.runtime,'inbox/sample-task/workflow.json',self.spec)
  self.model='opencode/deepseek-v4.1-flash-free'
 def write(self,root,path,data):
  p=root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(data));p.chmod(0o600);return p
 def state(self,stages):self.write(self.runtime,'factory-state.json',{'version':2,'tasks':{self.task:{'stages':stages,'signature':self.signature}}})
 def read(self):return q.read_jobs()['jobs'][0]
 def completed(self):
  self.state({s:{'status':'completed','model':self.model,'attempts':[{'seconds':27.09}]} for s in ('dev','review')})
  self.write(self.runtime,'factory-results/sample-task/dev/validation.json',{'status':'passed','generated':{'status':'passed','test_count':3,'output_tail':'PRIVATE'},'acceptance':{'status':'passed','test_count':3}})
  self.write(self.runtime,'factory-results/sample-task/review/verdict.json',{'verdict':'pass','findings':[]})
  for i,(sid,name) in enumerate([('dev','validation.json'),('review','verdict.json')]):
   prefix=f'factory-results/sample-task/{sid}/';digest=hashlib.sha256((self.runtime/(prefix+name)).read_bytes()).hexdigest();sig=hashlib.sha256((self.signature+':'+str(i)+':'+json.dumps(self.spec['stages'][i],sort_keys=True)).encode()).hexdigest();self.write(self.runtime,prefix+'.commit.json',{'signature':sig,'hashes':{name:digest}})
 def telemetry(self,age=0,**changes):
  now=datetime.now(timezone.utc);start=(now-timedelta(seconds=100)).isoformat()
  self.write(self.runtime,'.call-sample-task-dev.json',{'task':self.task,'stage':'dev','model':self.model,'started_utc':start})
  data=dict(schema='nf-telemetry/1',task=self.task,stage='dev',started_utc=start,updated_utc=(now-timedelta(seconds=age)).isoformat(),distinct_progress_events=5,repeated_events=1,silence_warnings=0,elapsed_seconds=100,seconds_since_progress=4,idle_limit=900,warning_limit=120,hard_limit=14400,finished=False,stop_reason=None,private='SECRET_FIXTURE')
  data.update(changes)
  return self.write(self.runtime,'.telemetry-sample-task-dev.json',data)
 def test_telemetry_recent_stale_finished(self):
  self.telemetry();self.assertEqual(self.read()['stages'][0]['telemetry']['status'],'recent')
  self.assertNotIn('SECRET_FIXTURE',json.dumps(self.read()))
  self.telemetry(30);self.assertEqual(self.read()['stages'][0]['telemetry']['status'],'stale')
  self.telemetry(finished=True);self.assertEqual(self.read()['stages'][0]['telemetry']['status'],'finished')
 def test_telemetry_claim_and_shape(self):
  for change in (dict(started_utc='2025-01-01T00:00:00+00:00'),dict(distinct_progress_events=True),dict(seconds_since_progress=101),dict(stop_reason='PRIVATE'),dict(stage='review')):
   self.telemetry(**change);self.assertIsNone(self.read()['stages'][0]['telemetry'])
 def test_telemetry_unsafe_and_inactive(self):
  p=self.telemetry();p.unlink();p.symlink_to('/etc/passwd');self.assertIsNone(self.read()['stages'][0]['telemetry'])
  p.unlink();self.telemetry();self.job['status']='queued';self.write(self.queue,'jobs/sample-task.json',self.job);self.assertIsNone(self.read()['stages'][0]['telemetry'])
 def test_timer_read_only(self):
  with patch.object(q.subprocess,'run') as run:
   run.return_value.returncode=0
   run.return_value.stdout='ActiveState=active\nNextElapseUSecRealtime=Sun 2026-12-06 09:30:00.000000 UTC\n'
   self.assertEqual(real_timer_status(),{'state':'active','next_utc':'2026-12-06T09:30:00+00:00'})
   self.assertIn('show',run.call_args.args[0]);self.assertEqual(run.call_args.kwargs['timeout'],2)
   run.side_effect=q.subprocess.TimeoutExpired('systemctl',2)
   self.assertEqual(real_timer_status()['state'],'unknown')
 def test_queued(self):
  self.job.update(status='queued',attempts_started=0);self.write(self.queue,'jobs/sample-task.json',self.job)
  self.assertEqual([x['status'] for x in self.read()['stages']],['pending','pending'])
 def test_claim(self):
  self.write(self.runtime,'.call-sample-task-dev.json',{'task':self.task,'stage':'dev','model':self.model})
  s=self.read()['stages'];self.assertEqual(s[0]['status'],'started');self.assertEqual(s[1]['status'],'unknown')
 def test_accepted(self):
  self.completed();self.job.update(status='accepted',runtime_returncode=0,verify_returncode=0);self.write(self.queue,'jobs/sample-task.json',self.job)
  r=self.read();self.assertTrue(r['verified']);self.assertEqual([x['status'] for x in r['stages']],['completed','completed']);self.assertEqual(r['stages'][0]['validation']['acceptance_count'],3);self.assertEqual(r['stages'][1]['review']['verdict'],'pass');self.assertNotIn('PRIVATE',json.dumps(r))
 def test_stage_signature_mismatch(self):
  self.completed();self.spec['stages'][0]['instructions']='changed';self.write(self.runtime,'inbox/sample-task/workflow.json',self.spec)
  r=self.read()['stages'][0];self.assertEqual(r['status'],'unknown');self.assertIsNone(r['validation'])
 def test_inconsistent_queue_acceptance(self):
  self.completed();self.job.update(status='accepted',runtime_returncode=2,verify_returncode=0);self.write(self.queue,'jobs/sample-task.json',self.job)
  self.assertFalse(self.read()['verified'])
 def test_hash_mismatch(self):
  self.completed();self.write(self.runtime,'factory-results/sample-task/review/verdict.json',{'verdict':'pass','findings':['tampered']})
  r=self.read()['stages'][1];self.assertEqual(r['status'],'unknown');self.assertIsNone(r['review'])
 def test_no_commit(self):
  self.state({'dev':{'status':'completed'}});self.assertEqual(self.read()['stages'][0]['status'],'unknown')
 def test_blocked(self):
  self.state({'review':{'status':'blocked_review','review_verdict':'fail','review_findings':['PRIVATE']}});r=self.read();self.assertFalse(r['verified']);self.assertEqual(r['stages'][1]['review']['finding_count'],1);self.assertNotIn('PRIVATE',json.dumps(r))
 def test_unsafe(self):
  p=self.runtime/'inbox/sample-task/workflow.json';p.unlink();p.symlink_to('/etc/passwd');self.assertEqual(self.read()['stages'],[])
 def test_bad_shape(self):
  self.write(self.runtime,'factory-state.json',{'version':2,'tasks':[]});self.assertEqual(self.read()['stages'][0]['status'],'unknown')
 def test_intermediate_symlink(self):
  p=self.runtime/'inbox';p.rename(self.runtime/'renamed');p.symlink_to(self.runtime/'renamed',target_is_directory=True);self.assertEqual(self.read()['stages'],[])
 def test_runtime_permissions(self):
  self.runtime.chmod(0o755);self.assertEqual(self.read()['stages'],[])
if __name__=='__main__':unittest.main(verbosity=2)
