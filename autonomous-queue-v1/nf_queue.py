#!/usr/bin/env python3
"""Night Factory: opt-in, single-worker, durable queue atop Workflow Runtime 1.0.
No model logic, no V8.6 writes, no automatic retry after uncertain execution.
"""
from __future__ import annotations
import argparse, datetime as dt, fcntl, json, os, re, subprocess, sys, tempfile
from pathlib import Path

NAME = 'night-factory-queue'
WORKFLOW = Path.home()/'.local/bin/night-factory-workflow'
ROOT = Path.home()/'.local/share/night-factory/autonomous-queue-v1/state'
ID = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.-]{0,80}$')
UTC = dt.timezone.utc
class Stop(Exception): pass

def secure_dir(p):
    p=Path(p).expanduser().absolute()
    if p.is_symlink(): raise Stop('UNSAFE_SYMLINK_DIRECTORY')
    p.mkdir(parents=True,exist_ok=True,mode=0o700)
    if p.stat().st_mode & 0o077: raise Stop('DIRECTORY_NOT_PRIVATE_0700')
    return p

def secure_file(p):
    if p.is_symlink(): raise Stop('UNSAFE_SYMLINK_FILE')
    if p.exists() and (not p.is_file() or p.stat().st_mode & 0o077): raise Stop('FILE_NOT_PRIVATE_0600')

def atomic_json(path,obj):
    secure_file(path)
    fd,name=tempfile.mkstemp(prefix='.tmp-',dir=path.parent)
    try:
        os.fchmod(fd,0o600)
        with os.fdopen(fd,'w',encoding='utf-8') as fp:
            json.dump(obj,fp,indent=2,ensure_ascii=False);fp.write('\n');fp.flush();os.fsync(fp.fileno())
        os.replace(name,path)
        dirfd=os.open(path.parent,os.O_RDONLY)
        try:os.fsync(dirfd)
        finally:os.close(dirfd)
    finally:
        if os.path.exists(name):os.unlink(name)

def atomic_text(path,content):
    secure_file(path)
    fd,name=tempfile.mkstemp(prefix='.tmp-',dir=path.parent)
    try:
        os.fchmod(fd,0o600)
        with os.fdopen(fd,'w',encoding='utf-8') as fp:
            fp.write(content);fp.flush();os.fsync(fp.fileno())
        os.replace(name,path)
    finally:
        if os.path.exists(name):os.unlink(name)

def now():return dt.datetime.now(UTC)
def clock(value):
    try:
        parsed=dt.datetime.fromisoformat(value.replace('Z','+00:00'))
        if parsed.tzinfo is None:raise ValueError('timezone required')
        return parsed.astimezone(UTC)
    except (ValueError,TypeError) as e:raise Stop('INVALID_TIME_USE_ISO8601_WITH_OFFSET') from e

def entries(root):
    out=root/'jobs';secure_dir(out);return out

def jobfile(root,task):
    if not ID.fullmatch(task) or task in ('.','..'):raise Stop('INVALID_TASK_ID')
    return entries(root)/(task+'.json')

def load(path):
    secure_file(path)
    obj=json.loads(path.read_text(encoding='utf-8'))
    if obj.get('schema')!='nf-queue/1' or obj.get('task')!=path.stem: raise Stop('JOB_CORRUPT')
    return obj

def command(parts,timeout=32400):
    if not WORKFLOW.is_file() or WORKFLOW.is_symlink():raise Stop('WORKFLOW_RUNTIME_NOT_INSTALLED')
    return subprocess.run([str(WORKFLOW),*parts],capture_output=True,text=True,timeout=timeout,check=False)

def submit(root,task,source,start,authorization):
    if not authorization:raise Stop('SUBMISSION_REQUIRES_--authorize-real')
    path=jobfile(root,task)
    if path.exists() or path.is_symlink():raise Stop('JOB_ALREADY_REGISTERED')
    # Run runtime preparation first; no models, strictly V8.6-compatible source.
    proc=command(['prepare','--source',str(source),'--task',task],timeout=45)
    if proc.returncode:raise Stop('WORKFLOW_PREPARE_REFUSED: '+proc.stderr[-160:].strip())
    created={'schema':'nf-queue/1','task':task,'not_before':clock(start).isoformat(),
             'authorized':True,'status':'queued','created_utc':now().isoformat(),
             'runtime':'workflow-v1','attempts_started':0}
    atomic_json(path,created)
    print('QUEUED',task,'NOT_BEFORE',created['not_before'])

def status(root):
    result=[]
    for p in sorted(entries(root).glob('*.json')):
        r=load(p)
        result.append({k:r.get(k) for k in ('task','not_before','status','attempts_started')})
    print(json.dumps(result,indent=2,ensure_ascii=False))

def report(root,item,stdout_hint=''):
    task=item['task'];accepted=item['status']=='accepted'
    # Never include raw model output; only controlled status/paths.
    text=(f'# Night Factory — Resultado de {task}\n\n'
          f'- **Estado:** {item["status"]}\n'
          f'- **Autorización:** concedida al registrar la tarea\n'
          f'- **Intentos iniciados:** {item["attempts_started"]}\n'
          f'- **Comprobación independiente:** {"PASS" if accepted else "NO ACEPTADA / PENDIENTE"}\n'
          f'- **Detalle:** `night-factory-workflow verify --task {task}`\n'
          f'- **Artefactos:** `~/.local/share/night-factory/workflow-v1/data/factory-results/{task}/`\n'
          f'- **Informe del runtime:** `~/.local/share/night-factory/workflow-v1/data/{task}-acceptance.json`\n')
    if not accepted:text+='\nNo se reintentará automáticamente: requiere revisión manual.\n'
    atomic_text(root/(task+'-RESULTADO.md'),text)

def run_due(root,workflow_cmd=command):
    lock=root/'worker.lock';secure_file(lock)
    with lock.open('a+',encoding='utf-8') as lk:
        os.fchmod(lk.fileno(),0o600)
        try:fcntl.flock(lk,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            print('WORKER_BUSY');return 0
        # Any orphaned running job requires manual intervention; never retry.
        for p in sorted(entries(root).glob('*.json')):
            obj=load(p)
            if obj['status']=='running':
                obj['status']='needs_review';obj['reason']='INTERRUPTED_OR_UNKNOWN_OUTCOME'
                atomic_json(p,obj);report(root,obj)
        # One job per invocation; timer will wake again for next job.
        for p in sorted(entries(root).glob('*.json')):
            item=load(p)
            if item['status']!='queued' or clock(item['not_before'])>now():continue
            item['status']='running';item['attempts_started']+=1
            item['started_utc']=now().isoformat();atomic_json(p,item)
            try:
                done=workflow_cmd(['run','--task',item['task'],'--authorize-real'])
                verified=workflow_cmd(['verify','--task',item['task']],timeout=60) if done.returncode==0 else None
                good=done.returncode==0 and verified is not None and verified.returncode==0
                item['status']='accepted' if good else 'needs_review'
                item['runtime_returncode']=done.returncode
                item['verify_returncode']=verified.returncode if verified is not None else None
            except (subprocess.TimeoutExpired,OSError,Stop):
                item['status']='needs_review';item['reason']='WORKER_FAILURE_OR_TIMEOUT'
            item['finished_utc']=now().isoformat();atomic_json(p,item);report(root,item)
            print('RESULT',item['task'],item['status']);return 0 if item['status']=='accepted' else 2
        print('NO_DUE_WORK');return 0

def main(argv=None):
    ap=argparse.ArgumentParser(description='Night Factory queued workflows (user-authorized)')
    ap.add_argument('--root',type=Path,default=ROOT,help=argparse.SUPPRESS)
    sub=ap.add_subparsers(dest='op',required=True)
    p=sub.add_parser('submit');p.add_argument('--task',required=True);p.add_argument('--source',required=True,type=Path)
    p.add_argument('--not-before',required=True);p.add_argument('--authorize-real',action='store_true')
    sub.add_parser('status');sub.add_parser('run-due')
    args=ap.parse_args(argv)
    try:
        root=secure_dir(args.root)
        if args.op=='submit':submit(root,args.task,args.source,args.not_before,args.authorize_real)
        elif args.op=='status':status(root)
        else:return run_due(root)
        return 0
    except (Stop,ValueError,OSError,json.JSONDecodeError) as exc:
        print('BLOCKED:',str(exc)[:180],file=sys.stderr);return 2
if __name__=='__main__':raise SystemExit(main())
