#!/usr/bin/env python3
"""Chromium E2E, stdlib-only: app navigation -> button -> real fixture API -> DOM checks.
Runs against an isolated copy of the static UI; never reads user plans or invokes AI.
"""
from __future__ import annotations
import http.server, json, os, shutil, subprocess, sys, tempfile, threading, signal
from pathlib import Path
from unittest.mock import patch
import server

ROOT=Path(__file__).resolve().parent
E2E_JS=r'''"use strict";
(async()=>{
 const report={schema:'nf-gui-browser-e2e/1',checks:{},errors:[],requests:[]};
 const errors=report.errors;
 addEventListener('error',e=>errors.push('JS_ERROR:'+String(e.message).slice(0,120)));
 addEventListener('unhandledrejection',e=>errors.push('UNHANDLED_REJECTION:'+String(e.reason).slice(0,120)));
 const oldFetch=window.fetch;
 window.fetch=async(...args)=>{const u=String(args[0]);try{const resp=await oldFetch(...args);if(u.includes('api/engine-fixture'))report.requests.push({endpoint:'engine-fixture',status:resp.status});return resp;}catch(e){if(u.includes('api/engine-fixture'))report.requests.push({endpoint:'engine-fixture',error:'NETWORK_ERROR'});throw e}};
 const sleep=t=>new Promise(r=>setTimeout(r,t));
 const set=(name,ok)=>report.checks[name]=!!ok;
 for(let k=0;k<40&&!document.querySelector('[data-view="activity"]');k++)await sleep(50);
 const nav=document.querySelector('[data-view="activity"]');
 set('navigation_present',!!nav);if(nav)nav.click();
 await sleep(100);
 set('activity_visible',!!document.querySelector('#view-activity.view.active'));
 const b=document.querySelector('#runEngineFixture');set('button_present',!!b);
 if(b)b.click();
 for(let k=0;k<150;k++){
  const t=document.querySelector('#engineFixtureResult')?.textContent||'';
  if(t.includes('Simulación completada')||t.includes('Simulación incompleta')||t.includes('Error en integración'))break;
  await sleep(100);
 }
 const r=document.querySelector('#engineFixtureResult');const t=r?.textContent||'';
 set('success_heading',t.includes('Simulación completada'));
 set('engine_invoked',t.includes('Motor original invocado'));
 set('two_of_two',t.includes('2/2 etapas'));
 set('two_stage_nodes',r?.querySelectorAll('.engine-fixture-node').length===2);
 set('both_commits',r?.querySelectorAll('.engine-fixture-node small').length===2&&[...r.querySelectorAll('.engine-fixture-node small')].every(x=>x.textContent.includes('Commit verificado')));
 set('real_agent_not_used',t.includes('Agentes reales: NO'));
 set('request_success',report.requests.length===1&&report.requests[0].status===201);
 const open=document.querySelector('#openEngineFlow');set('studio_action_present',!!open);if(open)open.click();
 for(let k=0;k<40&&document.querySelectorAll('#flowNodes .flow-node').length!==2;k++)await sleep(50);
 set('studio_visible',!!document.querySelector('#view-workflows.view.active'));
 set('studio_fixture_label',(document.querySelector('#flowContext')?.textContent||'').includes('SIMULACIÓN AISLADA'));
 set('studio_fixture_nodes',document.querySelectorAll('#flowNodes .flow-node').length===2);
 const flowNodes=[...document.querySelectorAll('#flowNodes .flow-node')];
 set('studio_fixture_names',flowNodes.length===2&&flowNodes[0].textContent.includes('prepare')&&flowNodes[1].textContent.includes('review'));
 if(flowNodes[1])flowNodes[1].click();
 set('inspector_fixture_review',(document.querySelector('#inspectorBody')?.textContent||'').includes('review'));
 set('simulation_playback_locked',document.querySelector('#simulateFlow')?.disabled===true);
 document.querySelector('#demoFlow')?.click();await sleep(100);
 set('demo_restored',document.querySelectorAll('#flowNodes .flow-node').length===4&&document.querySelector('#simulateFlow')?.disabled===false);
 if(!report.checks.studio_fixture_nodes){const canvas=document.querySelector('#studioCanvas');report.diagnostics={canvas_width:canvas?.clientWidth??null,canvas_offset_width:canvas?.offsetWidth??null,flow_nodes:document.querySelectorAll('#flowNodes .flow-node').length,view_active:!!document.querySelector('#view-workflows.view.active')};}
 set('no_js_errors',errors.length===0);
 const pre=document.createElement('pre');pre.id='nf-browser-e2e-result';pre.textContent=JSON.stringify(report);document.body.appendChild(pre);
 document.documentElement.dataset.nfE2e='done';
})();'''


def run_browser_e2e():
    chromium=shutil.which('chromium') or shutil.which('chromium-browser') or shutil.which('google-chrome')
    if not chromium:
        return {'status':'SKIP','reason':'CHROMIUM_NOT_INSTALLED'}
    with tempfile.TemporaryDirectory(prefix='nf095-browser-e2e-') as td:
        tmp=Path(td)
        for name in ('app.js','styles.css'):
            shutil.copyfile(ROOT/name,tmp/name)
        html=(ROOT/'index.html').read_text(encoding='utf-8')
        html=html.replace('</body>','<script src="e2e.js" defer></script></body>')
        (tmp/'index.html').write_text(html,encoding='utf-8')
        (tmp/'e2e.js').write_text(E2E_JS,encoding='utf-8')
        assets=dict(server.ASSETS)
        with patch.object(server,'ROOT',tmp),patch.dict(server.ASSETS,{'/e2e.js':'e2e.js'}),patch.dict(server.TYPES,{'js':'text/javascript; charset=utf-8'}):
            httpd=http.server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
            httpd.daemon_threads=True
            httpd.block_on_close=False
            th=threading.Thread(target=httpd.serve_forever,daemon=True);th.start()
            url=f'http://127.0.0.1:{httpd.server_port}/{server.TOKEN}/'
            args=[chromium,'--headless=new','--disable-gpu','--disable-dev-shm-usage','--no-first-run','--no-default-browser-check',f'--user-data-dir={tmp / "chromium-profile"}','--virtual-time-budget=13000','--dump-dom',url]
            # Chromium sandbox stays enabled for unprivileged user; running as root in CI needs --no-sandbox.
            if os.geteuid()==0:args.insert(1,'--no-sandbox')
            proc=None
            try:
                child=subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,start_new_session=True)
                try:
                    stdout,stderr=child.communicate(timeout=18)
                except subprocess.TimeoutExpired:
                    try:os.killpg(child.pid,signal.SIGKILL)
                    except OSError:pass
                    child.communicate(timeout=3)
                    return {'status':'BLOCKED','reason':'CHROMIUM_TIMEOUT'}
                proc=subprocess.CompletedProcess(args,child.returncode,stdout,stderr)
            except OSError:
                return {'status':'BLOCKED','reason':'CHROMIUM_LAUNCH_UNAVAILABLE'}
            finally:
                httpd.shutdown();httpd.server_close();th.join(timeout=3)
            if proc.returncode!=0:
                return {'status':'BLOCKED','reason':'CHROMIUM_EXIT_NONZERO','exit_code':proc.returncode,'stderr_category':'BROWSER_STARTUP_ERROR'}
            from html import unescape
            import re
            found=re.search(r'<pre id="nf-browser-e2e-result">(.*?)</pre>',proc.stdout,re.S)
            if not found:return {'status':'BLOCKED','reason':'BROWSER_REPORT_NOT_FOUND'}
            try: result=json.loads(unescape(found.group(1)))
            except json.JSONDecodeError:return {'status':'FAIL','reason':'BROWSER_REPORT_INVALID'}
            checks=result.get('checks',{})
            return {'status':'PASS' if checks and all(checks.values()) else 'FAIL','checks':checks,'errors':result.get('errors',[]),'requests':result.get('requests',[])}

if __name__=='__main__':
    result=run_browser_e2e()
    print(json.dumps(result,ensure_ascii=False,indent=2),flush=True)
    sys.exit(0 if result['status']=='PASS' else 2 if result['status'] in {'BLOCKED','SKIP'} else 1)
