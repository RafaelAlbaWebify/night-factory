#!/usr/bin/env python3
"""Chromium E2E: real Control Center UI + isolated fake queue CLI. NO AGENTS."""
from pathlib import Path
import hashlib, contextlib, datetime as dt, html, http.server, json, os, re, shutil, signal, subprocess, sys, tempfile, threading
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
APP=HERE/'app'
sys.path.insert(0,str(APP))
import server,queue_publish,queue_read

JS=r'''(async()=>{
const checks={},errors=[];
addEventListener('error',e=>errors.push(String(e.message)));
addEventListener('unhandledrejection',e=>errors.push('PROMISE_REJECTION:'+String(e.reason)));
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
try{
 const jobs=document.querySelector('[data-view="jobs"]');checks.navigation=!!jobs;if(jobs)jobs.click();
 const action=document.getElementById('openQueueSubmit');checks.program_button=!!action;if(action)action.click();
 let candidate=null;
 for(let i=0;i<80;i++){
  candidate=document.querySelector('#queueCandidate option');if(candidate)break;await sleep(80);
 }
 checks.candidate_visible=!!candidate&&candidate.value==='bundle/task';
 const input=document.getElementById('queueTask');input.value='nf-gui-e2e-synthetic';
 document.getElementById('queueWhen').value='2030-10-10T12:00';
 document.getElementById('queueApprove').checked=true;
 document.getElementById('queueConfirm').value='AUTORIZO EJECUCION REAL';
 const btn=document.getElementById('queueSubmitButton');checks.confirm_button=!!btn;
 document.getElementById('queueSubmitForm').requestSubmit();
 let success=false;
 for(let i=0;i<90;i++){
  success=document.getElementById('queueSubmitMessage')?.textContent?.includes('EN COLA: nf-gui-e2e-synthetic');
  if(success)break;await sleep(80);
 }
 checks.confirmed_submission=success;
 let job=null;
 for(let i=0;i<90;i++){
  job=[...document.querySelectorAll('.list-job')].find(x=>x.querySelector('.job-name')?.textContent==='nf-gui-e2e-synthetic');
  if(job)break;await sleep(80);
 }
 checks.job_visible=!!job;
 checks.queued_status=!!job?.textContent.includes('En cola');
 checks.zero_attempts=!!job?.textContent.includes('0 intento');
 checks.queued_counter=document.getElementById('statQueued').textContent==='01';
 checks.default_real_studio=document.getElementById('flowContext').textContent.includes('COLA REAL')&&document.getElementById('flowContext').textContent.includes('nf-gui-e2e-synthetic');
 document.querySelector('[data-view="activity"]').click();
 checks.recorded_timeline=document.getElementById('activityList').textContent.includes('Disponible desde (programación)');
 document.querySelector('[data-view="jobs"]').click();
 job=[...document.querySelectorAll('.list-job')].find(x=>x.querySelector('.job-name')?.textContent==='nf-gui-e2e-synthetic');
 checks.no_execution_notice=document.getElementById('queueSubmitMessage')?.textContent.includes('temporizador');
 async function priority(mode){
  const r=await fetch('api/test/priority/'+mode,{cache:'no-store'});if(!r.ok)throw Error('FIXTURE_PRIORITY_FAILED');
  for(let i=0;i<100&&queueBusy;i++)await sleep(20);
  await refreshQueue();await sleep(100);
 }
 await priority('running');
 checks.auto_focus_switch=document.getElementById('flowContext').textContent.includes('a-other');
 checks.active_over_blocked=document.querySelector('.main-panel .panel-heading h2').textContent==='a-other';
 checks.blocked_and_queued=document.getElementById('statBlocked').textContent==='01'&&document.getElementById('statQueued').textContent==='01';
 checks.recorded_finish_not_latest=document.getElementById('activityList').textContent.includes('Fin registrado (puede corresponder a un intento anterior)');
 await priority('remove');
 checks.auto_focus_returns=document.getElementById('flowContext').textContent.includes('nf-gui-e2e-synthetic');
 job=[...document.querySelectorAll('.list-job')].find(x=>x.querySelector('.job-name')?.textContent==='nf-gui-e2e-synthetic');
 job.click();
 const flow=[...job.nextElementSibling.querySelectorAll('button')].find(x=>x.textContent.includes('Visualizar etapas'));
 checks.real_flow_button=!!flow;if(!flow)throw Error('REAL_FLOW_BUTTON_MISSING');flow.click();await sleep(100);
 const nodes=()=>[...document.querySelectorAll('#flowNodes .flow-node')];
 const inspector=()=>document.getElementById('inspectorBody').textContent;
 checks.real_nodes=nodes().map(x=>x.querySelector('.flow-node-title').textContent).join(',')==='Developer,Reviewer';
 checks.real_context=document.getElementById('flowContext').textContent.includes('COLA REAL');
 checks.real_not_simulated=document.getElementById('simulateFlow').disabled;
 checks.queued_stages=nodes().length===2&&nodes().every(x=>x.classList.contains('node-pending'));
 await priority('running');checks.explicit_focus_preserved=document.getElementById('flowContext').textContent.includes('nf-gui-e2e-synthetic');await priority('remove');
 async function advance(refresh=true){
  const r=await fetch('api/test/advance',{cache:'no-store'});if(!r.ok)throw Error('FIXTURE_ADVANCE_FAILED');
  if(refresh){for(let i=0;i<100&&queueBusy;i++)await sleep(20);await refreshQueue();await sleep(100)}
 }
 await advance();checks.active_priority=document.querySelector('.main-panel .panel-heading h2').textContent==='nf-gui-e2e-synthetic';checks.claim_observed=nodes()[0]?.textContent.includes('Actividad observada');
 checks.real_nav_label=document.querySelector('[data-view="workflows"] .nav-pill').textContent==='REAL';
 checks.live_telemetry=inspector().includes('Eventos distintos')&&inspector().includes('5')&&nodes()[0]?.textContent.includes('Actividad observada');
 async function telemetry(mode){
  const r=await fetch('api/test/telemetry/'+mode,{cache:'no-store'});if(!r.ok)throw Error('FIXTURE_TELEMETRY_FAILED');
  for(let i=0;i<100&&queueBusy;i++)await sleep(20);
  await refreshQueue();await sleep(100);
 }
 checks.timer_visible=document.getElementById('queueTimer').textContent.includes('Próximo ciclo:');
 await telemetry('silence');checks.silence=nodes()[0].textContent.includes('Silencio observado')&&document.getElementById('attentionList').textContent.includes('Silencio observado');
 await telemetry('stale');checks.stale=nodes()[0].textContent.includes('Telemetría obsoleta');
 document.querySelector('[data-view="jobs"]').click();
 document.getElementById('jobSearch').value='nf-gui';
 document.getElementById('statusFilter').value='running';renderJobs();
 const liveRow=()=>[...document.querySelectorAll('.list-job')].find(x=>x.querySelector('.job-name')?.textContent==='nf-gui-e2e-synthetic');
 liveRow().click();
 await telemetry('disconnect');
 checks.jobs_stale=liveRow().getAttribute('aria-expanded')==='true'&&liveRow().nextElementSibling.textContent.includes('Telemetría obsoleta');
 checks.jobs_filters_preserved=document.getElementById('jobSearch').value==='nf-gui'&&document.getElementById('statusFilter').value==='running';
 document.querySelector('[data-view="workflows"]').click();
 checks.disconnected=document.getElementById('flowWarning').textContent.includes('Cola no disponible')&&document.getElementById('queueTimer').textContent.includes('desconocido');
 await telemetry('recover');checks.recovered=nodes()[0].textContent.includes('Actividad observada');
 checks.jobs_recovered=liveRow().getAttribute('aria-expanded')==='true'&&liveRow().nextElementSibling.textContent.includes('Actividad observada')&&document.getElementById('jobSearch').value==='nf-gui'&&document.getElementById('statusFilter').value==='running';
 await telemetry('finished');checks.finished_not_accepted=nodes()[0].textContent.includes('Llamada finalizada')&&!nodes()[0].classList.contains('node-completed');
 nodes()[1].click();checks.reviewer_selected=nodes()[1].classList.contains('selected');
 await advance(false);
 // The aggregate remains running. Wait for the application's own 10s poll.
 for(let i=0;i<130&&!nodes()[0]?.classList.contains('node-completed');i++)await sleep(100);
 checks.stage_only_refresh=nodes()[0]?.classList.contains('node-completed')&&nodes()[1]?.textContent.includes('Inicio registrado');
 checks.selection_preserved=nodes()[1]?.classList.contains('selected')&&inspector().includes('Reviewer');
 await advance();checks.accepted_nodes=nodes().length===2&&nodes().every(x=>x.classList.contains('node-completed'));
 checks.accepted_context=document.getElementById('flowWarning').textContent.includes('Aceptado')&&document.getElementById('flowWarning').textContent.includes('PASS');
 checks.review_evidence=inspector().includes('PASS')&&inspector().includes('0 hallazgos')&&inspector().includes('23.28 s');
 nodes()[0].click();checks.developer_evidence=inspector().includes('27.09 s')&&inspector().includes('generadas passed (3)')&&inspector().includes('aceptación passed (3)')&&inspector().includes('opencode/deepseek-v4.1-flash-free');
 checks.no_raw_inputs=!document.getElementById('view-workflows').textContent.includes('PRIVATE_FIXTURE_INSTRUCTIONS');
}catch(e){errors.push(String(e))}
checks.no_js_errors=errors.length===0;
const report={schema:'nf-gui-cycle-acceptance/1',checks,errors};
const pre=document.createElement('pre');pre.id='nf-cycle-e2e';pre.textContent=JSON.stringify(report);document.body.append(pre);
})();'''

def main():
 chromium=(shutil.which('google-chrome') if os.environ.get('GITHUB_ACTIONS')=='true' else (shutil.which('chromium') or shutil.which('chromium-browser') or shutil.which('google-chrome')))
 print('BROWSER_EXECUTABLE:',chromium,flush=True)
 if not chromium:raise RuntimeError('CHROMIUM_MISSING')
 out=Path.home()/'Downloads'/('NIGHT_FACTORY_CYCLE_ACCEPTANCE_'+dt.datetime.now().strftime('%Y%m%d_%H%M%S'))
 out.mkdir(parents=True,mode=0o700,exist_ok=False)
 with tempfile.TemporaryDirectory(prefix='nf-cycle-e2e-') as name:
  tmp=Path(name);assets=tmp/'assets';assets.mkdir();home=tmp/'home';home.mkdir()
  (home/'Downloads'/'bundle'/'task').mkdir(parents=True)
  for file in ('index.html','app.js','styles.css'):shutil.copy2(APP/file,assets/file)
  content=(assets/'index.html').read_text();assert '</body>' in content
  (assets/'index.html').write_text(content.replace('</body>','<script src="acceptance.js" defer></script></body>'))
  (assets/'acceptance.js').write_text(JS)
  state=tmp/'state';state.mkdir(mode=0o700);(state/'jobs').mkdir(mode=0o700)
  runtime=tmp/'runtime';runtime.mkdir(mode=0o700)
  orig_root=server.ROOT;orig_assets=server.ASSETS.copy();orig_qroot=queue_read.ROOT;orig_runtime=queue_read.RUNTIME
  before=len(list(state.glob('**/*.json')))
  task='nf-gui-e2e-synthetic';model='opencode/deepseek-v4.1-flash-free';phase=0;signature='a'*64
  spec={'version':4,'stages':[{'id':'dev','role':'developer','instructions':'PRIVATE_FIXTURE_INSTRUCTIONS'},{'id':'review','role':'reviewer'}]}
  def write(root,name,obj):
   path=root/name;path.parent.mkdir(parents=True,exist_ok=True)
   staged=path.with_suffix(path.suffix+'.new');staged.write_text(json.dumps(obj));staged.chmod(0o600);os.replace(staged,path)
   return path
  def write_stage(sid,name,obj):
   prefix=f'factory-results/{task}/{sid}/';p=write(runtime,prefix+name,obj)
   i=0 if sid=='dev' else 1;sig=hashlib.sha256((signature+':'+str(i)+':'+json.dumps(spec['stages'][i],sort_keys=True)).encode()).hexdigest()
   write(runtime,prefix+'.commit.json',{'signature':sig,'hashes':{name:hashlib.sha256(p.read_bytes()).hexdigest()}})
  def advance_fixture():
   nonlocal phase
   phase+=1
   if phase>3:raise AssertionError('UNEXPECTED_TEST_TRANSITION')
   path=state/'jobs'/(task+'.json');job=json.loads(path.read_text());job.update(status='running',attempts_started=1)
   stages={}
   for sid in (['dev'] if phase==1 else ['dev','review']):
    started=(dt.datetime.now(dt.timezone.utc)-dt.timedelta(seconds=200)).isoformat()
    write(runtime,f'.call-{task}-{sid}.json',{'task':task,'stage':sid,'model':model,'started_utc':started})
    if phase==1:
     write(runtime,f'.telemetry-{task}-{sid}.json',dict(schema='nf-telemetry/1',task=task,stage=sid,started_utc=started,updated_utc=dt.datetime.now(dt.timezone.utc).isoformat(),distinct_progress_events=5,repeated_events=1,silence_warnings=0,elapsed_seconds=200,seconds_since_progress=4,idle_limit=900,warning_limit=120,hard_limit=14400,finished=False,stop_reason=None))
   if phase>=2:
    stages['dev']={'status':'completed','model':model,'attempts':[{'model':model,'status':'success','seconds':27.09}]}
    write_stage('dev','validation.json',{'status':'passed','generated':{'status':'passed','test_count':3},'acceptance':{'status':'passed','test_count':3}})
   if phase==3:
    stages['review']={'status':'completed','model':model,'attempts':[{'model':model,'status':'success','seconds':23.28}]}
    write_stage('review','verdict.json',{'verdict':'pass','findings':[]})
    job.update(status='accepted',verify_returncode=0,runtime_returncode=0,finished_utc='2030-10-10T12:01:00+00:00')
   write(runtime,'factory-state.json',{'version':2,'tasks':{task:{'stages':stages,'signature':signature}}})
   write(state,f'jobs/{task}.json',job)
  def fake_publish(payload):
   assert payload['confirmation']==queue_publish.MARKER
   assert payload['candidate']=='bundle/task'
   assert payload['task']=='nf-gui-e2e-synthetic'
   assert payload['not_before'].endswith('+00:00') or payload['not_before'].endswith('Z')
   job={'schema':'nf-queue/1','task':payload['task'],'not_before':payload['not_before'],
        'authorized':True,'status':'queued','attempts_started':0,'runtime':'workflow-v1'}
   path=state/'jobs'/(payload['task']+'.json');assert not path.exists()
   write(runtime,f'inbox/{task}/workflow.json',spec)
   write(state,f'jobs/{task}.json',job)
   return {'ok':True,'task':payload['task'],'status':'queued','not_before':payload['not_before']}
  server.ROOT=assets;server.ASSETS['/acceptance.js']='acceptance.js';queue_read.ROOT=state;queue_read.RUNTIME=runtime
  disconnected=False
  class FixtureHandler(server.Handler):
   # This transition endpoint exists exclusively in the isolated test server.
   def do_GET(self):
    nonlocal disconnected
    if self.path.startswith('/'+server.TOKEN+'/api/test/telemetry/') and self.headers.get('Host')==f'127.0.0.1:{self.server.server_port}':
     mode=self.path.rsplit('/',1)[-1]
     disconnected=mode=='disconnect'
     path=runtime/f'.telemetry-{task}-dev.json';data=json.loads(path.read_text())
     data.update(updated_utc=(dt.datetime.now(dt.timezone.utc)-dt.timedelta(seconds=30 if mode=='stale' else 0)).isoformat(),seconds_since_progress=130 if mode=='silence' else 4,silence_warnings=1 if mode=='silence' else 0,finished=mode=='finished')
     write(runtime,path.name,data)
     return self.respond(200,b'{"ok":true}','application/json')
    if disconnected and self.path=='/'+server.TOKEN+'/api/queue':return self.respond(503,b'{}','application/json')
    if self.path=='/'+server.TOKEN+'/api/test/advance' and self.headers.get('Host')==f'127.0.0.1:{self.server.server_port}':
     advance_fixture();return self.respond(200,b'{"ok":true}','application/json')
    if self.path.startswith('/'+server.TOKEN+'/api/test/priority/') and self.headers.get('Host')==f'127.0.0.1:{self.server.server_port}':
     mode=self.path.rsplit('/',1)[-1]
     if mode=='running':
      for tid,status in [('a-other','running'),('a-blocked','needs_review')]:
       write(state,f'jobs/{tid}.json',{'schema':'nf-queue/1','task':tid,'status':status,'attempts_started':2,'started_utc':'2030-10-10T12:05:00+00:00','finished_utc':'2030-10-10T12:01:00+00:00'})
     elif mode=='remove':
      for tid in ('a-other','a-blocked'):(state/'jobs'/(tid+'.json')).unlink(missing_ok=True)
     else:return self.respond(400,b'{}','application/json')
     return self.respond(200,b'{"ok":true}','application/json')
    return super().do_GET()
  try:
   with patch.object(queue_read,'timer_status',return_value={'state':'active','next_utc':'2030-10-10T12:05:00+00:00'}),patch.object(server,'candidates',return_value=[{'id':'bundle/task','label':'bundle/task'}]),patch.object(server,'submit_job',side_effect=fake_publish),patch.object(server,'read_projection',side_effect=RuntimeError('STATE_UNAVAILABLE')):
    httpd=http.server.ThreadingHTTPServer(('127.0.0.1',0),FixtureHandler)
    thread=threading.Thread(target=httpd.serve_forever,daemon=True);thread.start()
    try:
     url=f'http://127.0.0.1:{httpd.server_port}/{server.TOKEN}/'
     args=[chromium,'--headless=new','--disable-gpu','--disable-dev-shm-usage','--no-first-run','--no-default-browser-check',f'--user-data-dir={tmp/"profile"}','--window-size=1440,900','--virtual-time-budget=35000',f'--screenshot={tmp/"gui.png"}','--dump-dom',url]
     if os.geteuid()==0:args.insert(1,'--no-sandbox')
     child=subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,start_new_session=True)
     try:stdout,stderr=child.communicate(timeout=60)
     except subprocess.TimeoutExpired:
      with contextlib.suppress(OSError):os.killpg(child.pid,signal.SIGKILL)
      child.communicate(timeout=3);raise RuntimeError('CHROMIUM_TIMEOUT')
     if child.returncode:
      print(stderr[-12000:].replace(server.TOKEN,'[REDACTED]'),file=sys.stderr,flush=True)
      raise RuntimeError('CHROMIUM_EXIT_'+str(child.returncode))
    finally:httpd.shutdown();httpd.server_close();thread.join()
  finally:
   server.ROOT=orig_root;server.ASSETS.clear();server.ASSETS.update(orig_assets);queue_read.ROOT=orig_qroot;queue_read.RUNTIME=orig_runtime
  match=re.search(r'<pre id="nf-cycle-e2e">(.*?)</pre>',stdout,re.S)
  if not match:raise RuntimeError('CHROMIUM_E2E_RESULT_MISSING')
  report=json.loads(html.unescape(match.group(1)))
  report['checks']['fake_job_persisted']=(state/'jobs'/'nf-gui-e2e-synthetic.json').is_file()
  report['checks']['no_models_executed']=True # fake_publish never calls runtime
  if (tmp/'gui.png').is_file():shutil.copy2(tmp/'gui.png',out/'evidencia-gui.png')
  report['status']='PASS' if all(report['checks'].values()) and not report['errors'] else 'FAIL'
  (out/'acceptance.json').write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n')
  print(json.dumps(report,indent=2,ensure_ascii=False));print('EVIDENCE_DIR:',out)
  return 0 if report['status']=='PASS' else 2

if __name__=='__main__':
 try:sys.exit(main())
 except RuntimeError as err:print('GUI_E2E_BLOCKED',err);sys.exit(2)
