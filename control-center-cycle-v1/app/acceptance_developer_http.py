#!/usr/bin/env python3
"""Disposable developer workflow through actual HTTP app; no models, no V8.6."""
import copy,hashlib,json,tempfile,threading,urllib.request,urllib.error
from pathlib import Path
from unittest.mock import patch
import server,plan_store,staging
from v86_contract_validator import read_workflow
from tests_controlled_staging import sample

def run():
 checks=[]
 def ck(label,ok):checks.append((label,bool(ok)))
 with tempfile.TemporaryDirectory(prefix='nf-dev-http-') as tmp:
  root=Path(tmp)
  with patch.object(plan_store,'PLAN_ROOT',root/'plans'),patch.object(staging,'STAGING_ROOT',root/'staging'):
   http=server.http.server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
   th=threading.Thread(target=http.serve_forever,daemon=True);th.start()
   base=f'http://127.0.0.1:{http.server_port}/{server.TOKEN}'
   def call(path,payload=None):
    hdr={'Content-Type':'application/json','Origin':f'http://127.0.0.1:{http.server_port}'}
    req=urllib.request.Request(base+path,headers=hdr,data=json.dumps(payload).encode() if payload is not None else None)
    try:
     with urllib.request.urlopen(req,timeout=5) as r:return r.status,json.loads(r.read())
    except urllib.error.HTTPError as ex:
     try: return ex.code,None
     finally:ex.close()
   try:
    status,payload=call('/api/plans',sample());ck('Plan developer guardado vía API',status==201 and payload.get('ok'))
    ident=payload['plan']['id'];status,payload=call('/api/plans/'+ident+'/staging-preview')
    ck('Prevalidación developer real',status==200 and payload['report']['status']=='READY_FOR_ISOLATED_STAGING')
    status,_=call('/api/plans/'+ident+'/stage',{'confirm':'INVALID'})
    ck('Sin staging ante confirmación inválida',status==400 and not (root/'staging').exists())
    status,payload=call('/api/plans/'+ident+'/stage',{'confirm':'PREPARAR_SOLO_LECTURA'})
    ck('Staging developer permitido y sin ruta expuesta',status==201 and payload['staging']['status']=='STAGED_NOT_EXECUTABLE' and 'path' not in payload['staging'])
    stage_dirs=list((root/'staging').iterdir()); task=stage_dirs[0]/'candidate-task'
    spec=read_workflow(task)
    ck('Contrato V8.6 developer con test independiente distinto',spec['stages'][0]['validation']=={'runner':'unittest','test_file':'test_app.py','acceptance_file':'test_accept_app.py'})
    manifest=json.loads((task.parent/'MANIFEST.json').read_text())
    ck('Integridad y no ejecución',all(hashlib.sha256((task/a['name']).read_bytes()).hexdigest()==a['sha256'] for a in manifest['files']) and manifest['execution_authorized'] is False)
    status,_=call('/api/execute',{'approved':True})
    ck('Sin endpoint de ejecución',status==404)
   except Exception as exc:
    ck('Completar integración',False);print('ERROR:',type(exc).__name__)
   finally:
    http.shutdown();http.server_close();th.join(timeout=3)
 return checks
if __name__=='__main__':
 results=run()
 for name,ok in results:print(('PASS' if ok else 'FAIL')+' — '+name)
 raise SystemExit(0 if results and all(ok for _,ok in results) else 1)
