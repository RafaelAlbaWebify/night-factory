"""Night Factory V9: offline, read-only status projection and deterministic simulation.
No subprocesses, network, user service operations, or writes to V8.6 paths.
"""
from __future__ import annotations
import hashlib
import json
import re
from pathlib import Path

MAX_STATE = 2_000_000
MAX_TASKS = 1000
MAX_STAGES = 32
ID = re.compile(r'^[a-z0-9][a-z0-9_-]{1,48}$')
SENSITIVE = re.compile(r'(?i)(token|password|secret|authorization|credential|api[_-]?key|cookie|prompt|instructions|private|email|phone|url|path|reason|output_tail|test_failure_tail|review_findings)')
STAGE_STATUSES = {'completed', 'retry_pending', 'blocked_review', 'paused_quota', 'paused_error', 'running', 'failed', 'pending', 'interrupted'}

class InvalidSnapshot(ValueError):
    pass

def safe_id(key):
    return isinstance(key, str) and ID.fullmatch(key) is not None

def safe_scalar(s, maxlen=120):
    if not isinstance(s, str):
        return ''
    return ''.join(ch for ch in s[:maxlen] if ch.isprintable() and ch not in '<>\\')

def digest_bytes(data):
    return hashlib.sha256(data).hexdigest()

def read_snapshot(path):
    """Read an EXPLICIT regular file, no symlink, size bounded, no side effects."""
    p = Path(path)
    if p.is_symlink() or not p.is_file():
        raise InvalidSnapshot('Snapshot must be a regular non-symlink file')
    st = p.stat()
    if st.st_size > MAX_STATE:
        raise InvalidSnapshot('Snapshot too large')
    with p.open('rb') as f:
        raw = f.read(MAX_STATE + 1)
    if len(raw) > MAX_STATE:
        raise InvalidSnapshot('Snapshot too large')
    try:
        obj = json.loads(raw)
    except (ValueError, UnicodeDecodeError) as exc:
        raise InvalidSnapshot('Invalid JSON snapshot') from exc
    return obj, digest_bytes(raw)

def project_state(state):
    """Allowlist only status metadata. No raw prompts, paths, tokens or attempts details."""
    if not isinstance(state, dict) or state.get('version') != 2:
        raise InvalidSnapshot('Expected V8.6 state version 2')
    tasks = state.get('tasks')
    if not isinstance(tasks, dict) or len(tasks) > MAX_TASKS:
        raise InvalidSnapshot('Invalid task collection')
    rows, warnings = [], []
    for tid, task in sorted(tasks.items()):
        if not safe_id(tid) or not isinstance(task, dict):
            warnings.append('Invalid task identifier or object omitted')
            continue
        stages = task.get('stages', {})
        if not isinstance(stages, dict) or len(stages) > MAX_STAGES:
            warnings.append('Invalid stage collection omitted for ' + tid)
            stages = {}
        steps = []
        for sid, stage in sorted(stages.items()):
            if not safe_id(sid) or not isinstance(stage, dict):
                warnings.append('Invalid stage omitted for ' + tid)
                continue
            status = stage.get('status', 'pending')
            if not isinstance(status, str) or status not in STAGE_STATUSES:
                status = 'unknown'
            attempts = stage.get('attempts')
            attempt_count = min(len(attempts), 10000) if isinstance(attempts, list) else 0
            # Model is not surfaced; it could contain unexpected sensitive strings.
            steps.append({'id': sid, 'status': status, 'attempt_count': attempt_count})
        raw_status = task.get('status')
        status = raw_status if raw_status in ('completed', 'failed', 'running', 'pending', 'interrupted') else ('completed' if steps and all(x['status']=='completed' for x in steps) else 'in_progress')
        if any(x['status']=='blocked_review' for x in steps): status = 'blocked_review'
        elif any(x['status'] in ('paused_quota','paused_error') for x in steps): status = 'paused'
        rows.append({'id': tid, 'status': status, 'stages': steps, 'stage_count': len(steps)})
    cooldowns = state.get('model_cooldowns', {})
    # Count only; model names and timestamps not required in dashboard.
    cooldown_count = len(cooldowns) if isinstance(cooldowns, dict) else 0
    return {'schema': 'night-factory-v9-projection/1', 'source_schema': 'v8.6-state/2',
            'tasks': rows, 'task_count': len(rows), 'cooldown_count': cooldown_count,
            'warnings': warnings[:100]}

def simulate(events):
    """Deterministic offline state machine. Does not run agents or invoke adapters."""
    state = {}
    history = []
    allowed = {
       'new': {'pending'},
       'pending': {'running','blocked_review'},
       'running': {'completed','retry_pending','failed','interrupted','blocked_review'},
       'retry_pending': {'running','failed'},
       'interrupted': {'retry_pending','failed'},
       'blocked_review': {'pending'},
       'failed': set(), 'completed': set()
    }
    for index, event in enumerate(events):
        if not isinstance(event, dict) or set(event) != {'task','event','key'}:
            raise ValueError(f'event {index} has invalid schema')
        task, status, key = event['task'], event['event'], event['key']
        if not safe_id(task) or not safe_id(key) or status not in ('pending','running','completed','retry_pending','failed','interrupted','blocked_review'):
            raise ValueError(f'event {index} invalid values')
        current = state.setdefault(task, {'status':'new', 'seen':[], 'attempts':0})
        if key in current['seen']:
            history.append({'task':task,'event':status,'result':'duplicate_ignored'})
            continue
        if status not in allowed[current['status']]:
            history.append({'task':task,'event':status,'result':'invalid_transition'})
            continue
        current['status'] = status
        current['seen'].append(key)
        if status == 'running': current['attempts'] += 1
        history.append({'task':task,'event':status,'result':'applied'})
    public = {k:{'status':v['status'],'attempts':v['attempts']} for k,v in sorted(state.items())}
    return {'tasks': public, 'events':history}

DEMO_EVENTS = [
 {'task':'demo-build','event':'pending','key':'e01'},
 {'task':'demo-build','event':'running','key':'e02'},
 {'task':'demo-build','event':'retry_pending','key':'e03'},
 {'task':'demo-build','event':'running','key':'e04'},
 {'task':'demo-build','event':'completed','key':'e05'},
 {'task':'demo-build','event':'completed','key':'e05'},
 {'task':'demo-review','event':'pending','key':'e11'},
 {'task':'demo-review','event':'blocked_review','key':'e12'},
 {'task':'demo-interrupted','event':'pending','key':'e21'},
 {'task':'demo-interrupted','event':'running','key':'e22'},
 {'task':'demo-interrupted','event':'interrupted','key':'e23'},
]

def demo_projection():
    sim=simulate(DEMO_EVENTS)
    obj={'version':2,'tasks':{},'model_cooldowns':{},'last_run':None}
    for task, data in sim['tasks'].items():
        obj['tasks'][task]={'stages':{'01-agent': {'status':data['status'], 'attempts':[{} for _ in range(data['attempts'])]}}}
    return project_state(obj), sim
