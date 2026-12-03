"""Minimal GUI bridge to the already installed Night Factory queue CLI.
Select only bounded, verified candidate bundles in Downloads. No models from web server.
"""
from __future__ import annotations
import datetime as dt
import json, os, re, stat, subprocess
from pathlib import Path

DOWNLOADS=Path.home()/"Downloads"
CLI=Path.home()/".local/bin/night-factory-queue"
TASK=re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,80}$")
MARKER="AUTORIZO EJECUCION REAL"
class PublishError(Exception): pass

def candidates():
    root=DOWNLOADS
    if root.is_symlink() or not root.is_dir():return []
    items=[]
    # Only bounded depth, avoid recursive scans / reading arbitrary files.
    folders=[root]
    for _ in range(3):
        children=[]
        for parent in folders[:100]:
            try:
                for item in sorted(parent.iterdir())[:150]:
                    if item.is_dir() and not item.is_symlink() and len(children)<150:children.append(item)
            except OSError:continue
        folders=children
        for folder in folders:
            if len(items)>=75:break
            if (folder/'workflow.json').is_file() and not (folder/'workflow.json').is_symlink():
                try:
                    spec=json.loads((folder/'workflow.json').read_text(encoding='utf-8'))
                    if (spec.get('version')!=4 or len(spec.get('stages',[]))!=2
                        or [s.get('role') for s in spec['stages']]!=['developer','reviewer']):continue
                    if not spec['stages'][0].get('validation',{}).get('acceptance_file'):continue
                    output={(o.get('name'),o.get('kind')) for o in spec['stages'][1].get('outputs',[])}
                    if output!={("review.md","markdown"),("verdict.json","json")}:continue
                    # Inspect candidate safely, all immediate entries must be regular files.
                    if any(p.is_symlink() or not p.is_file() for p in folder.iterdir()):continue
                    files={p.name for p in folder.iterdir()}
                    if not set(spec.get('inputs',[])).issubset(files):continue
                    if len(files)>15 or sum(p.stat().st_size for p in folder.iterdir())>500_000:continue
                    items.append({'id':folder.relative_to(root).as_posix(),'label':folder.relative_to(root).as_posix()})
                except (OSError,ValueError,TypeError,KeyError,AttributeError):continue
    return items

def run_queue(args):
    if CLI.is_symlink() or not CLI.is_file():raise PublishError('COLA_NO_INSTALADA')
    try:
        return subprocess.run([str(CLI),*args],check=False,capture_output=True,text=True,timeout=60)
    except (OSError,subprocess.TimeoutExpired) as exc:raise PublishError('COLA_NO_DISPONIBLE') from exc

def submit_job(data):
    if not isinstance(data,dict) or set(data)!={'candidate','task','not_before','confirmation'}:
        raise PublishError('DATOS_INCOMPLETOS')
    if data['confirmation']!=MARKER:raise PublishError('AUTORIZACION_REQUERIDA')
    task=data['task']
    if not isinstance(task,str) or not TASK.fullmatch(task):raise PublishError('IDENTIFICADOR_INVALIDO')
    candidate=data['candidate']
    matches={row['id'] for row in candidates()}
    if not isinstance(candidate,str) or candidate not in matches:raise PublishError('ENCARGO_NO_DISPONIBLE')
    source=DOWNLOADS/candidate
    if source.is_symlink() or not source.is_dir():raise PublishError('ORIGEN_NO_SEGURO')
    stamp=data['not_before']
    if not isinstance(stamp,str) or len(stamp)>40:raise PublishError('FECHA_INVALIDA')
    try:
        when=dt.datetime.fromisoformat(stamp.replace('Z','+00:00'))
        if when.tzinfo is None:raise ValueError()
        when=when.astimezone(dt.timezone.utc)
    except ValueError as exc:raise PublishError('FECHA_INVALIDA') from exc
    if when<dt.datetime.now(dt.timezone.utc)-dt.timedelta(minutes=2):raise PublishError('FECHA_EN_EL_PASADO')
    result=run_queue(['submit','--task',task,'--source',str(source),'--not-before',when.isoformat(),'--authorize-real'])
    if result.returncode:
        # Do not expose subprocess stderr, absolute paths or source contents.
        raise PublishError('COLA_RECHAZO_ENCARGO_REVISAR_ESTADO')
    return {'ok':True,'task':task,'status':'queued','not_before':when.isoformat()}
