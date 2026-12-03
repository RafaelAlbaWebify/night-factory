"""V9 independent immutable plans; no V8.6 job execution or queue writes."""
from __future__ import annotations
import json, os, re, secrets
from datetime import datetime, timezone
from pathlib import Path
from draft_store import DRAFT_ROOT, DraftError, validate, check_root, MAX_DRAFTS
PLAN_ROOT=Path.home()/'.local'/'share'/'night-factory-v9'/'plans'
MAX_FILE=128*1024
STAGE_RE=re.compile(r'^[a-z][a-z0-9_-]{1,39}$')
PLAN_RE=re.compile(r'^plan-[0-9a-f]{24}$')
ROLES={'planner','developer','reviewer','writer','auditor'}
KINDS={'json':'.json','markdown':'.md','python':'.py','text':None}
FILE_RE=re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$')

def valid_stage_text(value, key, required=True, max_len=500):
    if not isinstance(value,str):raise DraftError('INVALID_'+key)
    value=value.strip()
    if len(value)>max_len or (required and not value) or any(ord(c)<32 and c not in '\n\t' for c in value) or '\x7f' in value:raise DraftError('INVALID_'+key)
    return value

def validate_plan(payload, projects):
    if not isinstance(payload,dict) or set(payload)-{'title','project_id','objective','constraints','acceptance','stages','input_files'}:raise DraftError('INVALID_PLAN')
    base=validate({k:payload.get(k) for k in ('title','project_id','objective','constraints','acceptance')},projects)
    stages=payload.get('stages')
    if not isinstance(stages,list) or not 1<=len(stages)<=12:raise DraftError('INVALID_STAGE_COUNT')
    from controlled_inputs import validate_inputs
    input_files=validate_inputs(payload.get('input_files',[]))
    normalized=[];seen=set()
    for i,stage in enumerate(stages):
        if not isinstance(stage,dict) or set(stage)-{'id','name','inputs','outputs','acceptance','depends_on','role','instructions','typed_outputs','validation'}:raise DraftError('INVALID_STAGE')
        sid=stage.get('id');dep=stage.get('depends_on',[])
        if not isinstance(sid,str) or not STAGE_RE.fullmatch(sid) or sid in seen:raise DraftError('INVALID_STAGE_ID')
        if not isinstance(dep,list) or len(dep)>12 or any(not isinstance(d,str) for d in dep) or len(dep)!=len(set(dep)):raise DraftError('INVALID_DEPENDENCY')
        seen.add(sid)
        role=stage.get('role','')
        if not isinstance(role,str) or (role and role not in ROLES):raise DraftError('INVALID_ROLE')
        instructions=valid_stage_text(stage.get('instructions',''),'INSTRUCTIONS',required=False,max_len=10000)
        out=stage.get('typed_outputs',[])
        if not isinstance(out,list) or len(out)>8:raise DraftError('INVALID_TYPED_OUTPUTS')
        outputs_seen=set();typed=[]
        for item in out:
            if not isinstance(item,dict) or set(item)!={'name','kind'}:raise DraftError('INVALID_TYPED_OUTPUT')
            name=item['name'];kind=item['kind']
            if not isinstance(name,str) or not FILE_RE.fullmatch(name) or name in ('.','..') or name in outputs_seen or not isinstance(kind,str) or kind not in KINDS:raise DraftError('INVALID_TYPED_OUTPUT')
            if KINDS[kind] and not name.endswith(KINDS[kind]):raise DraftError('OUTPUT_EXTENSION')
            if name in {'workflow.json','validation.json'}:raise DraftError('RESERVED_OUTPUT')
            outputs_seen.add(name);typed.append({'name':name,'kind':kind})
        validation=stage.get('validation')
        if validation is not None:
            if not isinstance(validation,dict) or set(validation)!={'test_file','acceptance_file'} or not all(isinstance(v,str) for v in validation.values()):raise DraftError('INVALID_VALIDATION')
            if role!='developer':raise DraftError('INVALID_VALIDATION_ROLE')
        normalized.append({'validation':validation,'id':sid,'name':valid_stage_text(stage.get('name'),'NAME',max_len=80),'inputs':valid_stage_text(stage.get('inputs'),'INPUTS',max_len=500),'outputs':valid_stage_text(stage.get('outputs'),'OUTPUTS',max_len=500),'acceptance':valid_stage_text(stage.get('acceptance'),'STAGE_ACCEPTANCE',max_len=750),'depends_on':dep,'role':role,'instructions':instructions,'typed_outputs':typed,'status':'proposed'})
    ids=set(seen)
    graph={s['id']:s['depends_on'] for s in normalized}
    for sid,deps in graph.items():
        if sid in deps or any(d not in ids for d in deps):raise DraftError('INVALID_DEPENDENCY')
    seen_done=set();visiting=set()
    def visit(sid):
        if sid in visiting:raise DraftError('DEPENDENCY_CYCLE')
        if sid in seen_done:return
        visiting.add(sid)
        for d in graph[sid]:visit(d)
        visiting.remove(sid);seen_done.add(sid)
    for sid in graph:visit(sid)
    # Disallow dependencies on later stages: the editable UI's left-to-right sequence must be executable as displayed.
    order={s['id']:i for i,s in enumerate(normalized)}
    if any(order[d]>=order[sid] for sid,dep in graph.items() for d in dep):raise DraftError('DEPENDENCY_ORDER')
    return {**base,'stages':normalized,'input_files':input_files}

def save_plan(payload, projects, root=None):
    record=validate_plan(payload,projects)
    root=check_root(root or PLAN_ROOT)
    if len(list_plans(root))>=MAX_DRAFTS:raise DraftError('PLAN_LIMIT')
    ident='plan-'+secrets.token_hex(12)
    value={'schema':('night-factory-v9-plan/3' if record['input_files'] or any(s.get('validation') for s in record['stages']) else 'night-factory-v9-plan/2'),'id':ident,'created_utc':datetime.now(timezone.utc).isoformat(timespec='seconds'), 'status':'proposed','execution_authorized':False,'target_queue':None,**record}
    data=json.dumps(value,ensure_ascii=False,indent=2).encode()
    if len(data)>MAX_FILE:raise DraftError('PLAN_TOO_LARGE')
    target=root/(ident+'.json'); flags=os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,'O_NOFOLLOW',0)
    fd=os.open(str(target),flags,0o600)
    try:
        with os.fdopen(fd,'wb') as f:f.write(data);f.flush();os.fsync(f.fileno())
    except BaseException:
        target.unlink(missing_ok=True);raise
    return value

def read_plan(ident,root=None):
    if not isinstance(ident,str) or not PLAN_RE.fullmatch(ident):raise DraftError('INVALID_PLAN_ID')
    root=check_root(root or PLAN_ROOT)
    path=root/(ident+'.json')
    if path.is_symlink() or not path.is_file() or path.stat().st_size>MAX_FILE:raise DraftError('PLAN_NOT_FOUND')
    value=json.loads(path.read_text(encoding='utf-8'))
    if value.get('id')!=ident or value.get('schema') not in ('night-factory-v9-plan/1','night-factory-v9-plan/2','night-factory-v9-plan/3') or value.get('execution_authorized') is not False:raise DraftError('INVALID_PLAN')
    return value

def list_plans(root=None):
    root=Path(root or PLAN_ROOT)
    if not root.exists():return []
    check_root(root);out=[]
    for path in sorted(root.glob('plan-*.json'),reverse=True):
        if len(out)>=MAX_DRAFTS:break
        try:
            record=read_plan(path.stem,root)
            out.append({'id':record['id'],'title':record['title'],'created_utc':record['created_utc'],'project_id':record['project_id'],'stage_count':len(record['stages']),'status':'proposed'})
        except (OSError,ValueError,TypeError,KeyError):continue
    return out
