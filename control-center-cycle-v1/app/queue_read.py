"""Read-only, bounded presentation of the existing NF queue. No agent invocations."""
from pathlib import Path
import json, re, stat, os, hashlib, subprocess
from datetime import datetime, timezone
from contextlib import ExitStack

ROOT=Path.home()/'.local/share/night-factory/autonomous-queue-v1/state'
TASK=re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.-]{0,80}$')
ALLOWED={'queued','running','accepted','needs_review'}
RUNTIME=Path.home()/'.local/share/night-factory/workflow-v1/data'
STAGE_ID=re.compile(r'^[a-z0-9][a-z0-9_-]{1,48}$')
MODEL=re.compile(r'^opencode/[a-zA-Z0-9_.-]{1,100}-free$')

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

def _runtime_json(parts, limit=262144, expected_hash=None):
    """Private runtime root; archived engine may create 0644 files below it.
    Open each component relative to a pinned directory FD, never follow links.
    """
    with ExitStack() as stack:
        def opened(path, flags, parent=None):
            fd=os.open(path, flags|os.O_NOFOLLOW|os.O_CLOEXEC, dir_fd=parent)
            stack.callback(os.close,fd)
            return fd
        root=RUNTIME.absolute()
        fd=opened(root.anchor,os.O_RDONLY|os.O_DIRECTORY)
        for name in root.parts[1:]:
            fd=opened(name,os.O_RDONLY|os.O_DIRECTORY,fd)
        info=os.fstat(fd)
        if info.st_uid!=os.getuid() or info.st_mode & 0o077: raise QueueUnavailable('UNSAFE_RUNTIME_ROOT')
        for name in parts[:-1]:
            fd=opened(name,os.O_RDONLY|os.O_DIRECTORY,fd)
            info=os.fstat(fd)
            if info.st_uid!=os.getuid() or info.st_mode & 0o022: raise QueueUnavailable('UNSAFE_RUNTIME_DIR')
        f=opened(parts[-1],os.O_RDONLY|os.O_NONBLOCK,fd)
        before=os.fstat(f)
        if not stat.S_ISREG(before.st_mode) or before.st_uid!=os.getuid() or before.st_mode & 0o022 or before.st_size>limit:
            raise QueueUnavailable('UNSAFE_RUNTIME_FILE')
        with os.fdopen(os.dup(f),'rb') as stream: data=stream.read(limit+1)
        after=os.fstat(f)
        if len(data)>limit or (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns): raise QueueUnavailable('RUNTIME_CHANGED')
        if expected_hash is not None and (not isinstance(expected_hash,str) or hashlib.sha256(data).hexdigest()!=expected_hash):
            raise QueueUnavailable('RUNTIME_HASH_MISMATCH')
        value=json.loads(data)
        if not isinstance(value,dict): raise QueueUnavailable('INVALID_RUNTIME_JSON')
        return value


def _optional(parts,limit=262144,expected_hash=None):
    try: return _runtime_json(parts,limit,expected_hash)
    except (OSError,ValueError,TypeError,RecursionError,QueueUnavailable): return None


def _date(value: object) -> str:
    if not isinstance(value,str) or len(value)>48:
        return ''
    try:
        parsed=datetime.fromisoformat(value.replace('Z','+00:00'))
        return parsed.isoformat() if parsed.tzinfo is not None else ''
    except ValueError:
        return ''


def _count(value):
    return value if type(value) is int and 0<=value<=1000000 else None


def _model(value):
    return value if isinstance(value,str) and MODEL.fullmatch(value) else None


def _seconds(value):
    return value if type(value) in (int,float) and 0<=value<=86400 else None


def _dict(value): return value if isinstance(value,dict) else {}


def _telemetry(task,sid,claim,job_status,stage_status):
    if job_status!='running' or stage_status in ('completed','blocked_review','failed') or not claim:return None
    data=_optional(('.telemetry-'+task+'-'+sid+'.json',),8192)
    if not data or data.get('schema')!='nf-telemetry/1' or data.get('task')!=task or data.get('stage')!=sid:return None
    started=_date(claim.get('started_utc')); updated=_date(data.get('updated_utc'))
    if not started or not updated or _date(data.get('started_utc'))!=started:return None
    start=datetime.fromisoformat(started); stamp=datetime.fromisoformat(updated)
    age=(datetime.now(timezone.utc)-stamp).total_seconds()
    if stamp<start or age<0:return None
    counts={k:_count(data.get(k)) for k in ('distinct_progress_events','repeated_events','silence_warnings')}
    times={k:_seconds(data.get(k)) for k in ('elapsed_seconds','seconds_since_progress','idle_limit','warning_limit','hard_limit')}
    if any(v is None for v in (*counts.values(),*times.values())):return None
    if not 0<times['warning_limit']<=times['idle_limit']<times['hard_limit'] or times['seconds_since_progress']>times['elapsed_seconds']:return None
    finished=data.get('finished')
    if type(finished) is not bool:return None
    reason=data.get('stop_reason')
    if reason not in (None,'OBSERVABLE_IDLE_LIMIT','EMERGENCY_WALL_LIMIT','OUTPUT_LIMIT'):return None
    return dict(counts,**times,updated_utc=updated,age_seconds=round(age,2),
                status='finished' if finished else 'stale' if age>20 else 'recent',stop_reason=reason)

def _project(task, job, snapshot):
    if not STAGE_ID.fullmatch(task) or job.get('runtime','workflow-v1')!='workflow-v1': return []
    spec=_optional(('inbox',task,'workflow.json'))
    if not spec or spec.get('version')!=4: return []
    stages=spec.get('stages')
    if not isinstance(stages,list) or len(stages)!=2 or not all(isinstance(s,dict) for s in stages): return []
    ids=[s.get('id') for s in stages]
    if not all(isinstance(s,str) and STAGE_ID.fullmatch(s) for s in ids) or len(set(ids))!=2 or [s.get('role') for s in stages]!=['developer','reviewer']: return []
    entry=_dict(_dict(snapshot.get('tasks')).get(task)) if snapshot.get('version')==2 else {}
    recorded=_dict(entry.get('stages'))
    signature=entry.get('signature')
    signature=signature if isinstance(signature,str) and re.fullmatch(r'[0-9a-f]{64}',signature) else None
    result=[]
    for i,stage in enumerate(stages):
        sid=ids[i]; st=_dict(recorded.get(sid)); status=st.get('status')
        if not isinstance(status,str) or status not in {'completed','running','pending','blocked_review','failed','paused_quota','paused_error','retry_pending','interrupted'}: status='unknown'
        if job['status']=='queued' and not st: status='pending'
        claim=_optional(('.call-'+task+'-'+sid+'.json',),8192)
        claimed=bool(claim and claim.get('task')==task and claim.get('stage')==sid and _model(claim.get('model')))
        attempts=st.get('attempts'); attempts=attempts if isinstance(attempts,list) else []
        last=_dict(attempts[-1]) if attempts else {}
        model=_model(st.get('model')) or _model(last.get('model'))
        if claimed and not model: model=_model(claim.get('model'))
        if claimed and status=='unknown' and job['status']=='running': status='started'
        if claimed and job['status']=='queued': status='unknown'
        item={'id':sid,'role':stage['role'],'status':status,'attempt_count':len(attempts) if attempts else (1 if claimed else (0 if status=='pending' else None)), 'model':model,'seconds':_seconds(last.get('seconds')), 'claim_started':claimed,'validation':None,'review':None}
        # The durable claim records a start, not a live process heartbeat.
        prefix=('factory-results',task,sid)
        commit=_optional(prefix+('.commit.json',))
        expected=hashlib.sha256((signature+':'+str(i)+':'+json.dumps(stage,sort_keys=True)).encode()).hexdigest() if signature else None
        hashes=_dict(commit.get('hashes')) if commit and expected and commit.get('signature')==expected else {}
        if status=='completed' and not hashes: item['status']='unknown'
        if status=='completed' and hashes:
            if i==0 and isinstance(hashes.get('validation.json'),str):
                val=_optional(prefix+('validation.json',),expected_hash=hashes['validation.json']) or {}
                generated=_dict(val.get('generated')); acceptance=_dict(val.get('acceptance'))
                if val.get('status') in ('passed','failed') and generated.get('status') in ('passed','failed') and acceptance.get('status') in ('passed','failed'):
                    item['validation']={'status':val['status'],'generated_status':generated['status'],'acceptance_status':acceptance['status'],'generated_count':_count(generated.get('test_count')),'acceptance_count':_count(acceptance.get('test_count'))}
            if i==1 and isinstance(hashes.get('verdict.json'),str):
                verdict=_optional(prefix+('verdict.json',),expected_hash=hashes['verdict.json']) or {}
                if verdict.get('verdict') in ('pass','fail') and isinstance(verdict.get('findings'),list): item['review']={'verdict':verdict['verdict'],'finding_count':len(verdict['findings'])}
        if status=='completed':
            if i==0 and (not item['validation'] or any(item['validation'][k]!='passed' for k in ('status','generated_status','acceptance_status')) or any(item['validation'][k] is None for k in ('generated_count','acceptance_count'))): item['status']='unknown'
            if i==1 and (not item['review'] or item['review']['verdict']!='pass' or item['review']['finding_count']!=0): item['status']='unknown'
        if status=='blocked_review' and st.get('review_verdict') in ('pass','fail') and isinstance(st.get('review_findings'),list): item['review']={'verdict':st['review_verdict'],'finding_count':len(st['review_findings'])}
        item['telemetry']=_telemetry(task,sid,claim if claimed else None,job['status'],item['status'])
        result.append(item)
    return result

def timer_status():
    """Bounded read-only query; no caller-controlled arguments or service writes."""
    unknown={'state':'unknown','next_utc':None}
    try:
        proc=subprocess.run(['/usr/bin/systemctl','--user','--no-pager','--timestamp=us',
            'show','night-factory-queue.timer','--property=ActiveState,NextElapseUSecRealtime'],
            stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,timeout=2,
            env={**os.environ,'LC_ALL':'C','TZ':'UTC'},check=False)
        if proc.returncode or len(proc.stdout)>4096:return unknown
        props=dict(line.split('=',1) for line in proc.stdout.splitlines() if '=' in line)
        state=props.get('ActiveState')
        if state not in ('active','inactive','failed','activating','deactivating'):return unknown
        value=props.get('NextElapseUSecRealtime','')
        stamp=None
        if state=='active':
            for fmt in ('%a %Y-%m-%d %H:%M:%S.%f UTC','%a %Y-%m-%d %H:%M:%S UTC'):
                try:stamp=datetime.strptime(value,fmt).replace(tzinfo=timezone.utc).isoformat();break
                except ValueError:pass
        return {'state':state,'next_utc':stamp}
    except (OSError,ValueError,subprocess.SubprocessError):return unknown

def read_jobs():
    jobs=_root();result=[]
    snapshot=_optional(('factory-state.json',),2*1024*1024) or {}
    for path in sorted(jobs.glob('*.json'))[:500]:
        if not TASK.fullmatch(path.stem):continue
        try:
            raw=json.loads(_regular_private(path,8192))
            if not isinstance(raw,dict) or raw.get('schema')!='nf-queue/1' or raw.get('task')!=path.stem or raw.get('status') not in ALLOWED:continue
            attempts=raw.get('attempts_started')
            if not isinstance(attempts,int) or isinstance(attempts,bool) or attempts<0:continue
            result.append({'id':path.stem,'state':raw['status'],'attempts':attempts,
               'not_before':_date(raw.get('not_before')),
               'started':_date(raw.get('started_utc')),
               'finished':_date(raw.get('finished_utc')),
               'reconciled':_date(raw.get('reconciled_utc')),
               'stages':_project(path.stem,raw,snapshot),
               'verified':raw['status']=='accepted' and raw.get('authorized') is True and attempts>0 and all(type(raw.get(k)) is int and raw[k]==0 for k in ('runtime_returncode','verify_returncode')),
               'has_report':(ROOT/(path.stem+'-RESULTADO.md')).is_file() and not (ROOT/(path.stem+'-RESULTADO.md')).is_symlink()})
        except (OSError,ValueError,TypeError,RecursionError,QueueUnavailable):continue
    return {'ok':True,'jobs':result,'source':'autonomous-queue-v1','timer':timer_status()}

def read_report(task):
    _root()
    if not TASK.fullmatch(task):raise QueueUnavailable('INVALID_TASK')
    path=ROOT/(task+'-RESULTADO.md')
    # only reports whose job exists and is schema-valid; do not follow links
    job=ROOT/'jobs'/(task+'.json')
    raw=json.loads(_regular_private(job,8192))
    if not isinstance(raw,dict) or raw.get('schema')!='nf-queue/1' or raw.get('task')!=task:raise QueueUnavailable('INVALID_JOB')
    return {'ok':True,'id':task,'report':_regular_private(path,16384)}
