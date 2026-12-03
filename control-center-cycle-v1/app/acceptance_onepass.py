#!/usr/bin/env python3
"""Disposable end-to-end acceptance checks; never touches installed Night Factory."""
import hashlib,json,tempfile,threading,urllib.request,urllib.error
from pathlib import Path
from unittest.mock import patch
import server,plan_store,staging
from v86_contract_validator import read_workflow

BASE={'title':'Documentación automática de prueba','project_id':'none','objective':'Crear una guía de instalación reproducible','constraints':'Trabajo de prueba aislado, sin red ni ejecución','acceptance':'Documento Markdown con criterios verificables','stages':[{'id':'plan','name':'Planificación','inputs':'Objetivo','outputs':'guia','acceptance':'Guía completa','depends_on':[],'role':'planner','instructions':'Redactar una guía independiente de instalación con comprobaciones reproducibles y objetivas.','typed_outputs':[{'name':'guide.md','kind':'markdown'}]}]}

def run():
    checks=[]
    def record(label, ok, detail=''):
        checks.append({'name':label,'status':'PASS' if ok else 'FAIL','detail':detail})
    with tempfile.TemporaryDirectory(prefix='nf-acceptance-') as tmp:
        root=Path(tmp)
        with patch.object(plan_store,'PLAN_ROOT',root/'plans'),patch.object(staging,'STAGING_ROOT',root/'staging'):
            http=server.http.server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
            t=threading.Thread(target=http.serve_forever,daemon=True);t.start()
            host=f'http://127.0.0.1:{http.server_port}'
            base=f'{host}/{server.TOKEN}'
            def call(path,payload=None,origin=True):
                hdr={'Content-Type':'application/json'}
                if payload is not None and origin:hdr['Origin']=host
                req=urllib.request.Request(base+path,headers=hdr,data=json.dumps(payload).encode() if payload is not None else None)
                try:
                    with urllib.request.urlopen(req,timeout=5) as res:return res.status,json.loads(res.read())
                except urllib.error.HTTPError as ex:
                    try:return ex.code,None
                    finally:ex.close()
            try:
                code,saved=call('/api/plans',BASE)
                record('Guardar plan mediante HTTP',code==201 and saved.get('ok') is True)
                pid=saved['plan']['id'] if code==201 else None
                code,report=call(f'/api/plans/{pid}/staging-preview') if pid else (None,None)
                record('Prevalidación desde API',code==200 and report['report']['status']=='READY_FOR_ISOLATED_STAGING')
                code,_=call(f'/api/plans/{pid}/stage',{'confirm':'INVALID'}) if pid else (None,None)
                record('Rechazar materialización no confirmada',code==400 and not (root/'staging').exists())
                code,_=call(f'/api/plans/{pid}/stage',{'confirm':'PREPARAR_SOLO_LECTURA'},origin=False) if pid else (None,None)
                record('Protección del origen HTTP',code==403 and not (root/'staging').exists())
                code,stage_result=call(f'/api/plans/{pid}/stage',{'confirm':'PREPARAR_SOLO_LECTURA'}) if pid else (None,None)
                record('Materializar staging autorizado sin ejecutar',code==201 and stage_result['staging']['status']=='STAGED_NOT_EXECUTABLE' and 'path' not in stage_result['staging'])
                dirs=list((root/'staging').iterdir()) if (root/'staging').exists() else []
                task=dirs[0]/'candidate-task' if len(dirs)==1 else None
                try:
                    spec=read_workflow(task)
                    valid=spec['version']==4 and len(spec['stages'])==1
                except Exception:valid=False
                record('Contrato V8.6 read_workflow()',valid)
                if task:
                    manifest=json.loads((task.parent/'MANIFEST.json').read_text())
                    matched=all(hashlib.sha256((task/r['name']).read_bytes()).hexdigest()==r['sha256'] for r in manifest['files'])
                    record('Integridad SHA-256 de archivos',matched)
                    record('Bloqueo de ejecución y publicación',manifest['execution_authorized'] is False and manifest['queue_published'] is False)
                else:
                    record('Integridad SHA-256 de archivos',False)
                    record('Bloqueo de ejecución y publicación',False)
                bad=json.loads(json.dumps(BASE));bad['stages'][0]['role']='developer'
                code,dev=call('/api/plans',bad)
                code2,denied=call(f"/api/plans/{dev['plan']['id']}/staging-preview") if code==201 else (None,None)
                record('Developer exige aceptación independiente',code2==200 and 'INDEPENDENT_ACCEPTANCE_REQUIRED' in [x['code'] for x in denied['report']['issues']])
                code3,_=call(f"/api/plans/{dev['plan']['id']}/stage",{'confirm':'PREPARAR_SOLO_LECTURA'}) if code==201 else (None,None)
                record('Developer no materializable',code3==400 and len(list((root/'staging').iterdir()))==1)
                code4,_=call('/api/execute',{'confirm':'PREPARAR_SOLO_LECTURA'})
                record('Ninguna API de ejecución',code4==404)
            except Exception as exc:
                record('Flujo end-to-end',False,type(exc).__name__)
            finally:
                http.shutdown();http.server_close();t.join(timeout=3)
    return checks

if __name__=='__main__':
    checks=run()
    for c in checks:print(f"{c['status']} — {c['name']}")
    raise SystemExit(0 if all(c['status']=='PASS' for c in checks) else 1)
