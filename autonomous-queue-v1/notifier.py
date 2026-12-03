#!/usr/bin/env python3
"""Night Factory desktop notifications; read-only queue inspection, deduplicated delivery."""
from __future__ import annotations
import json, os, shutil, subprocess, sys, tempfile
from pathlib import Path

HOME=Path.home()
QUEUE=HOME/'.local/share/night-factory/autonomous-queue-v1/state'
LEDGER=QUEUE/'notifications-delivered.json'
FINAL={'accepted','needs_review'}

def _private(p):
    if p.is_symlink(): raise RuntimeError('SYMLINK_REFUSED')
    if p.exists() and (not p.is_file() or (p.stat().st_mode & 0o077)):
        raise RuntimeError('UNSAFE_FILE')

def notify_once(queue=QUEUE, ledger=None, sender=None):
    queue=Path(queue)
    ledger=Path(ledger) if ledger else queue/'notifications-delivered.json'
    if not queue.is_dir() or queue.is_symlink(): raise RuntimeError('UNSAFE_QUEUE')
    jobs=queue/'jobs'
    if not jobs.is_dir() or jobs.is_symlink(): raise RuntimeError('UNSAFE_JOBS')
    _private(ledger)
    done=json.loads(ledger.read_text()) if ledger.exists() else {}
    if not isinstance(done,dict): raise RuntimeError('UNSAFE_LEDGER')
    sender=sender or _send
    sent=0
    for p in sorted(jobs.glob('*.json')):
        _private(p)
        try: d=json.loads(p.read_text())
        except (ValueError,OSError): continue
        if d.get('schema')!='nf-queue/1' or d.get('task')!=p.stem: continue
        status=d.get('status')
        if status not in FINAL or not d.get('finished_utc'): continue
        identity=status+'|'+str(d['finished_utc'])
        if done.get(p.stem)==identity: continue
        title='Night Factory — tarea aceptada' if status=='accepted' else 'Night Factory — revisión necesaria'
        msg=f'{p.stem}: '+('finalizada correctamente; informe disponible.' if status=='accepted' else 'requiere revisión; no se reintentará automáticamente.')
        if not sender(title,msg,status):
            continue
        done[p.stem]=identity
        _atomic(ledger,done)
        sent+=1
    return sent

def _send(title,msg,status):
    exe=shutil.which('notify-send')
    if not exe: return False
    try:
        p=subprocess.run([exe,'--app-name=Night Factory','--urgency='+('normal' if status=='accepted' else 'critical'),title,msg],capture_output=True,timeout=8,check=False)
        return p.returncode==0
    except (OSError,subprocess.TimeoutExpired):return False

def _atomic(path,data):
    _private(path)
    fd,tmp=tempfile.mkstemp(prefix='.notify-',dir=path.parent)
    try:
        os.fchmod(fd,0o600)
        with os.fdopen(fd,'w') as f:
            json.dump(data,f,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

if __name__=='__main__':
    try: print('NOTIFICATIONS_SENT',notify_once())
    except (RuntimeError,OSError,ValueError) as e:
        print('NOTIFIER_ERROR',str(e),file=sys.stderr)
        sys.exit(0) # never break queue execution
