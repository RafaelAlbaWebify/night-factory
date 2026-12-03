"""Read-only, bounded presentation of the existing NF queue. No agent invocations."""
from pathlib import Path
import json, re, stat

ROOT=Path.home()/'.local/share/night-factory/autonomous-queue-v1/state'
TASK=re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.-]{0,80}$')
ALLOWED={'queued','running','accepted','needs_review'}

class QueueUnavailable(Exception): pass

def _regular_private(path, limit):
    if path.is_symlink(): raise QueueUnavailable('SYMLINK_REFUSED')
    info=path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_size>limit or (info.st_mode & 0o077):
        raise QueueUnavailable('UNSAFE_FILE')
    return path.read_text(encoding='utf-8')

def _root():
    if ROOT.is_symlink() or not ROOT.is_dir():raise QueueUnavailable('QUEUE_UNAVAILABLE')
    if ROOT.stat().st_mode & 0o077:raise QueueUnavailable('QUEUE_UNSAFE_DIR')
    jobs=ROOT/'jobs'
    if jobs.is_symlink() or not jobs.is_dir() or jobs.stat().st_mode & 0o077:raise QueueUnavailable('QUEUE_UNSAFE_JOBS')
    return jobs

def read_jobs():
    jobs=_root();result=[]
    for path in sorted(jobs.glob('*.json'))[:500]:
        if not TASK.fullmatch(path.stem):continue
        try:
            raw=json.loads(_regular_private(path,8192))
            if raw.get('schema')!='nf-queue/1' or raw.get('task')!=path.stem or raw.get('status') not in ALLOWED:continue
            attempts=raw.get('attempts_started')
            if not isinstance(attempts,int) or isinstance(attempts,bool) or attempts<0:continue
            result.append({'id':path.stem,'state':raw['status'],'attempts':attempts,
               'not_before':str(raw.get('not_before',''))[:48],
               'started':str(raw.get('started_utc',''))[:48],
               'finished':str(raw.get('finished_utc',''))[:48],
               'has_report':(ROOT/(path.stem+'-RESULTADO.md')).is_file() and not (ROOT/(path.stem+'-RESULTADO.md')).is_symlink()})
        except (OSError,ValueError,TypeError,UnicodeDecodeError,QueueUnavailable):continue
    return {'ok':True,'jobs':result,'source':'autonomous-queue-v1'}

def read_report(task):
    _root()
    if not TASK.fullmatch(task):raise QueueUnavailable('INVALID_TASK')
    path=ROOT/(task+'-RESULTADO.md')
    # only reports whose job exists and is schema-valid; do not follow links
    job=ROOT/'jobs'/(task+'.json')
    raw=json.loads(_regular_private(job,8192))
    if raw.get('schema')!='nf-queue/1' or raw.get('task')!=task:raise QueueUnavailable('INVALID_JOB')
    return {'ok':True,'id':task,'report':_regular_private(path,16384)}
