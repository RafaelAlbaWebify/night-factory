#!/usr/bin/env python3
"""Local server: readonly V8.6 metadata and restricted V9 draft writes. No agents."""
from __future__ import annotations
import http.server, json, secrets, threading, webbrowser, sys, tempfile, copy
from pathlib import Path
from urllib.parse import urlsplit
from secure_source import read_projection
from draft_store import create_draft, list_drafts, get_draft, discover_projects, DraftError
from plan_store import save_plan, list_plans, read_plan
from compatibility import assess
from staging import preview as staging_preview, stage as prepare_staging
from integrated_engine import run_stage
from bridge import check_candidate
from queue_read import read_jobs, read_report, QueueUnavailable
from queue_publish import candidates, submit_job, PublishError
PROJECTS=discover_projects()
PROJECT_IDS={p["id"] for p in PROJECTS}

ROOT=Path(__file__).resolve().parent
ASSETS={'/':'index.html','/index.html':'index.html','/styles.css':'styles.css','/app.js':'app.js'}
TYPES={'html':'text/html; charset=utf-8','css':'text/css; charset=utf-8','js':'text/javascript; charset=utf-8'}
TOKEN=secrets.token_urlsafe(24)
def run_fixture_safely():
    """Fixed fixture only: never load user plans or production queue in this route."""
    from plan_store import save_plan
    from staging import stage
    from integrated_engine import run_stage
    fixture = {
        'title':'Prueba de integración aislada', 'project_id':'none',
        'objective':'Comprobar el motor archivado sin agentes',
        'constraints':'Sin red, colas, modelos ni proyectos de usuario',
        'acceptance':'Dos etapas con salidas verificadas y commits',
        'stages':[
            {'id':'prepare','name':'Preparación','inputs':'Objetivo','outputs':'Resumen',
             'acceptance':'Markdown reproducible','depends_on':[], 'role':'planner',
             'instructions':'Crear un resumen sintético exclusivamente dentro del entorno temporal del test.',
             'typed_outputs':[{'name':'plan.md','kind':'markdown'}]},
            {'id':'review','name':'Revisión','inputs':'Resumen','outputs':'Informe',
             'acceptance':'JSON correcto','depends_on':['prepare'],'role':'auditor',
             'instructions':'Producir informe estructurado sintético y verificable sin agente real.',
             'typed_outputs':[{'name':'review.json','kind':'json'}]}
        ]
    }
    with tempfile.TemporaryDirectory(prefix='nf094-gui-fixture-') as tmp:
        root=Path(tmp)
        plan=save_plan(fixture,{'none'},root/'plans')
        stage_result=stage(plan,root/'staging')
        report=run_stage(Path(stage_result['path']))
        assert report['agent_executed'] is False
        assert report['production_queue_accessed'] is False
        return {key:report[key] for key in ('schema','status','stages','stages_completed','commits',
                'adapter_calls','engine_called','agent_executed','production_queue_accessed')}

class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        # Never log URL token or query contents
        return
    def do_GET(self):
        if self.headers.get('Host') != f'127.0.0.1:{self.server.server_port}':
            return self.respond(403, b'Forbidden')
        path=urlsplit(self.path).path
        if not path.startswith('/'+TOKEN+'/'):
            return self.respond(404,b'Not found')
        relative=path[len(TOKEN)+1:]
        if relative=='/api/queue/candidates':
            return self.respond(200,json.dumps({'ok':True,'candidates':candidates()}).encode(),'application/json; charset=utf-8')
        if relative=='/api/queue':
            try:return self.respond(200,json.dumps(read_jobs(),ensure_ascii=False).encode(), 'application/json; charset=utf-8')
            except (QueueUnavailable,OSError):return self.respond(503,b'{"ok":false,"error":"QUEUE_UNAVAILABLE"}', 'application/json; charset=utf-8')
        if relative.startswith('/api/queue/report/'):
            try:return self.respond(200,json.dumps(read_report(relative[len('/api/queue/report/'):]),ensure_ascii=False).encode(), 'application/json; charset=utf-8')
            except (QueueUnavailable,OSError,ValueError,UnicodeDecodeError):return self.respond(404,b'Not found')
        if relative=='/api/plans':
            return self.respond(200,json.dumps({'plans':list_plans()},ensure_ascii=False).encode(), 'application/json; charset=utf-8')
        if relative.startswith('/api/plans/') and relative.endswith('/staging-preview'):
            ident=relative[len('/api/plans/'):-len('/staging-preview')]
            try:
                report=staging_preview(read_plan(ident))
                return self.respond(200,json.dumps({'report':report},ensure_ascii=False).encode(), 'application/json; charset=utf-8')
            except (DraftError,OSError,ValueError,TypeError):return self.respond(404,b'Not found')
        if relative.startswith('/api/plans/') and relative.endswith('/compatibility'):
            ident=relative[len('/api/plans/'):-len('/compatibility')]
            try:
                report=assess(read_plan(ident))
                return self.respond(200,json.dumps({'report':report},ensure_ascii=False).encode(), 'application/json; charset=utf-8')
            except (DraftError,OSError,ValueError,TypeError):return self.respond(404,b'Not found')
        if relative.startswith('/api/plans/'):
            try:return self.respond(200,json.dumps({'plan':read_plan(relative[len('/api/plans/'):])},ensure_ascii=False).encode(),'application/json; charset=utf-8')
            except (DraftError,OSError,ValueError):return self.respond(404,b'Not found')
        if relative=='/api/projects':
            return self.respond(200,json.dumps({'projects':PROJECTS},ensure_ascii=False).encode(), 'application/json; charset=utf-8')
        if relative=='/api/drafts':
            return self.respond(200,json.dumps({'drafts':list_drafts()},ensure_ascii=False).encode(), 'application/json; charset=utf-8')
        if relative.startswith('/api/drafts/'):
            try:
                item=get_draft(relative[len('/api/drafts/'):])
                return self.respond(200,json.dumps({'draft':item},ensure_ascii=False).encode(), 'application/json; charset=utf-8')
            except (DraftError,OSError,ValueError):return self.respond(404,b'Not found')
        if relative=='/api/state':
            try:
                payload={'ok': True,'data': read_projection()}
            except Exception as exc:
                # No raw exception messages or filesystem paths in response
                code = str(exc) if str(exc) in {'STATE_MISSING','SYMLINK_IN_STATE_PATH','STATE_NOT_REGULAR','STATE_TOO_LARGE','STATE_CHANGED_DURING_READ'} else 'STATE_UNAVAILABLE'
                payload={'ok': False,'error':code}
            return self.respond(200,json.dumps(payload,ensure_ascii=False).encode(), 'application/json; charset=utf-8')
        name=ASSETS.get(relative)
        if not name:return self.respond(404,b'Not found')
        data=(ROOT/name).read_bytes()
        return self.respond(200,data,TYPES[name.rsplit('.',1)[-1]])
    def do_POST(self):
        if self.headers.get('Host') != f'127.0.0.1:{self.server.server_port}':return self.respond(403,b'Forbidden')
        # Enforce same-origin browser requests and application/json. No CORS.
        expected=f'http://127.0.0.1:{self.server.server_port}'
        if self.headers.get('Origin')!=expected:return self.respond(403,b'Forbidden')
        if self.headers.get('Content-Type','').split(';')[0].strip().lower()!='application/json':return self.respond(415,b'JSON only')
        route=urlsplit(self.path).path
        is_staging=route.startswith(f'/{TOKEN}/api/plans/') and route.endswith('/stage')
        is_fixture=route==f'/{TOKEN}/api/engine-fixture'
        is_queue_submit=route==f'/{TOKEN}/api/queue/submit'
        if route not in (f'/{TOKEN}/api/drafts',f'/{TOKEN}/api/plans') and not is_staging and not is_fixture and not is_queue_submit:return self.respond(404,b'Not found')
        try: count=int(self.headers.get('Content-Length',''))
        except ValueError:return self.respond(400,b'Bad length')
        if not (0<count<=(130000 if route.endswith('/plans') else 12000)):return self.respond(413,b'Invalid size')
        try:
            raw=self.rfile.read(count)
            data=json.loads(raw)
            if is_queue_submit:
                result=submit_job(data)
            elif is_fixture:
                if data != {'confirm':'SIMULAR_MOTOR_SIN_AGENTES'}:
                    return self.respond(400,b'Confirmation required')
                result={'ok':True,'report':run_fixture_safely()}
            elif is_staging:
                if data != {'confirm':'PREPARAR_SOLO_LECTURA'}:return self.respond(400,b'Confirmation required')
                ident=route[len(f'/{TOKEN}/api/plans/'):-len('/stage')]
                record=prepare_staging(read_plan(ident))
                # No host paths leaked through the API response.
                record.pop('path',None)
                result={'ok':True,'staging':record}
            else:
                record=save_plan(data,PROJECT_IDS) if route.endswith('/plans') else create_draft(data,PROJECT_IDS)
                result={'ok':True,'plan' if route.endswith('/plans') else 'draft':record}
            return self.respond(201,json.dumps(result,ensure_ascii=False).encode(),'application/json; charset=utf-8')
        except PublishError as exc:
            return self.respond(400,json.dumps({'ok':False,'error':str(exc)}).encode(),'application/json; charset=utf-8')
        except (ValueError,DraftError,UnicodeDecodeError) as exc:
            code=str(exc) if isinstance(exc,DraftError) else 'BAD_JSON'
            return self.respond(400,json.dumps({'ok':False,'error':code}).encode(),'application/json; charset=utf-8')
        except OSError:
            return self.respond(500,b'Cannot save draft')
    def respond(self,status,data,mime='text/plain; charset=utf-8'):
        self.send_response(status)
        self.send_header('Content-Type',mime)
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('X-Frame-Options','DENY')
        self.send_header('Content-Security-Policy',"default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
        self.send_header('Content-Length',str(len(data)))
        self.end_headers();self.wfile.write(data)

def main(open_browser=True):
    server=http.server.ThreadingHTTPServer(('127.0.0.1',0),Handler)
    url=f'http://127.0.0.1:{server.server_port}/{TOKEN}/'
    print('Night Factory Control Center 0.9.5 — staging aislado V9 + lectura V8.6',flush=True)
    print('V8.6 intacta; escritura aislada en V9 drafts/, plans/ y staging/; sin agentes.',flush=True)
    print('Abriendo:',url,flush=True)
    if open_browser:threading.Timer(.25,lambda:webbrowser.open(url)).start()
    try:server.serve_forever(poll_interval=.25)
    except KeyboardInterrupt:pass
    finally:server.server_close()
if __name__=='__main__':main()
