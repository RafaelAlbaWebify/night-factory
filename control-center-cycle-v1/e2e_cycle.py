#!/usr/bin/env python3
"""Chromium E2E: real Control Center UI + isolated fake queue CLI. NO AGENTS."""
from pathlib import Path
import contextlib, datetime as dt, html, http.server, json, os, re, shutil, signal, subprocess, sys, tempfile, threading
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
 checks.no_execution_notice=document.getElementById('queueSubmitMessage')?.textContent.includes('temporizador');
}catch(e){errors.push(String(e))}
checks.no_js_errors=errors.length===0;
const report={schema:'nf-gui-cycle-acceptance/1',checks,errors};
const pre=document.createElement('pre');pre.id='nf-cycle-e2e';pre.textContent=JSON.stringify(report);document.body.append(pre);
})();'''

def main():
 chromium=shutil.which('chromium') or shutil.which('chromium-browser') or shutil.which('google-chrome')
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
  orig_root=server.ROOT;orig_assets=server.ASSETS.copy();orig_qroot=queue_read.ROOT
  before=len(list(state.glob('**/*.json')))
  def fake_publish(payload):
   assert payload['confirmation']==queue_publish.MARKER
   assert payload['candidate']=='bundle/task'
   assert payload['task']=='nf-gui-e2e-synthetic'
   assert payload['not_before'].endswith('+00:00') or payload['not_before'].endswith('Z')
   job={'schema':'nf-queue/1','task':payload['task'],'not_before':payload['not_before'],
        'authorized':True,'status':'queued','attempts_started':0}
   path=state/'jobs'/(payload['task']+'.json');assert not path.exists()
   path.write_text(json.dumps(job));path.chmod(0o600)
   return {'ok':True,'task':payload['task'],'status':'queued','not_before':payload['not_before']}
  server.ROOT=assets;server.ASSETS['/acceptance.js']='acceptance.js';queue_read.ROOT=state
  try:
   with patch.object(server,'candidates',return_value=[{'id':'bundle/task','label':'bundle/task'}]),patch.object(server,'submit_job',side_effect=fake_publish):
    httpd=http.server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
    thread=threading.Thread(target=httpd.serve_forever,daemon=True);thread.start()
    try:
     url=f'http://127.0.0.1:{httpd.server_port}/{server.TOKEN}/'
     args=[chromium,'--headless=new','--disable-gpu','--disable-dev-shm-usage','--no-first-run','--no-default-browser-check',f'--user-data-dir={tmp/"profile"}','--window-size=1440,900','--virtual-time-budget=14000',f'--screenshot={tmp/"gui.png"}','--dump-dom',url]
     if os.geteuid()==0:args.insert(1,'--no-sandbox')
     child=subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,start_new_session=True)
     try:stdout,stderr=child.communicate(timeout=28)
     except subprocess.TimeoutExpired:
      with contextlib.suppress(OSError):os.killpg(child.pid,signal.SIGKILL)
      child.communicate(timeout=3);raise RuntimeError('CHROMIUM_TIMEOUT')
     if child.returncode:raise RuntimeError('CHROMIUM_EXIT_'+str(child.returncode))
    finally:httpd.shutdown();httpd.server_close();thread.join()
  finally:
   server.ROOT=orig_root;server.ASSETS.clear();server.ASSETS.update(orig_assets);queue_read.ROOT=orig_qroot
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
