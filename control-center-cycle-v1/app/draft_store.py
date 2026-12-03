"""Independent V9 draft storage. Never writes to Night Factory V8.6."""
from __future__ import annotations
import json, os, re, secrets, hashlib
from datetime import datetime, timezone
from pathlib import Path

DRAFT_ROOT=Path.home()/'.local'/'share'/'night-factory-v9'/'drafts'
MAX_DRAFTS=300
MAX_FILE=32*1024
TEMPLATE_STAGES=('01-plan','02-build','03-test','04-review')
class DraftError(ValueError): pass

def clean_text(value, field, limit, required=True):
    if not isinstance(value,str): raise DraftError('INVALID_'+field)
    value=value.strip()
    if (required and not value) or len(value)>limit or any(ord(c)<32 and c not in '\n\t' for c in value) or '\x7f' in value:
        raise DraftError('INVALID_'+field)
    return value

def validate(payload, allowed_projects):
    if not isinstance(payload,dict) or set(payload)-{'title','project_id','objective','constraints','acceptance'}:
        raise DraftError('INVALID_PAYLOAD')
    title=clean_text(payload.get('title'),'TITLE',100)
    obj=clean_text(payload.get('objective'),'OBJECTIVE',4000)
    restrictions=clean_text(payload.get('constraints',''),'CONSTRAINTS',2000,False)
    acceptance=clean_text(payload.get('acceptance'),'ACCEPTANCE',2500)
    project=payload.get('project_id','none')
    if not isinstance(project,str) or project not in allowed_projects:raise DraftError('INVALID_PROJECT')
    return {'title':title,'project_id':project,'objective':obj,'constraints':restrictions,'acceptance':acceptance}

def check_root(root):
    root=Path(root)
    # All preexisting components must be real directories, not symlinks
    chain=[];p=root
    while not p.exists() and not p.is_symlink(): chain.append(p);p=p.parent
    while p!=p.parent:
        if p.is_symlink() or (p.exists() and not p.is_dir()): raise DraftError('UNSAFE_DRAFT_LOCATION')
        p=p.parent
    for part in reversed(chain):part.mkdir(mode=0o700)
    if root.is_symlink() or not root.is_dir():raise DraftError('UNSAFE_DRAFT_LOCATION')
    root.chmod(0o700)
    return root

def list_drafts(root=None):
    root=Path(root or DRAFT_ROOT)
    if not root.exists():return []
    check_root(root)
    results=[]
    for p in sorted(root.glob('draft-*.json'),reverse=True):
        if len(results)>=MAX_DRAFTS:break
        if p.is_symlink() or not p.is_file() or p.stat().st_size>MAX_FILE:continue
        try:
            item=json.loads(p.read_text(encoding='utf-8'))
            if item.get('schema')=='night-factory-v9-draft/1' and isinstance(item.get('id'),str) and re.fullmatch('draft-[0-9a-f]{24}',item['id']) and p.name==item['id']+'.json':
                results.append({'id':item['id'],'title':item['title'],'project_id':item['project_id'],'created_utc':item['created_utc'],'stages':item['stages'],'status':'draft'})
        except (OSError,ValueError,TypeError,KeyError):continue
    return results

def create_draft(payload,projects,root=None):
    validated=validate(payload,projects)
    root=check_root(root or DRAFT_ROOT)
    if len(list_drafts(root))>=MAX_DRAFTS:raise DraftError('DRAFT_LIMIT')
    now=datetime.now(timezone.utc).isoformat(timespec='seconds')
    ident='draft-'+secrets.token_hex(12)
    record={'schema':'night-factory-v9-draft/1','id':ident,'created_utc':now,'status':'draft',**validated,
            'stages':[{'id':k,'status':'proposed','name':n} for k,n in zip(TEMPLATE_STAGES,('Planificación','Construcción','Validación','Revisión'))],
            'execution_authorized':False}
    target=root/(ident+'.json')
    encoded=json.dumps(record,ensure_ascii=False,indent=2).encode('utf-8')
    if len(encoded)>MAX_FILE:raise DraftError('DRAFT_TOO_LARGE')
    flags=os.O_WRONLY|os.O_CREAT|os.O_EXCL
    if hasattr(os,'O_NOFOLLOW'):flags|=os.O_NOFOLLOW
    fd=os.open(str(target),flags,0o600)
    try:
        with os.fdopen(fd,'wb') as f:f.write(encoded);f.flush();os.fsync(f.fileno())
    except BaseException:
        target.unlink(missing_ok=True);raise
    return record

def get_draft(ident,root=None):
    if not isinstance(ident,str) or not re.fullmatch(r'draft-[0-9a-f]{24}',ident):raise DraftError('INVALID_DRAFT_ID')
    root=Path(root or DRAFT_ROOT)
    check_root(root)
    p=root/(ident+'.json')
    if p.is_symlink() or not p.is_file() or p.stat().st_size>MAX_FILE:raise DraftError('DRAFT_NOT_FOUND')
    record=json.loads(p.read_text(encoding='utf-8'))
    if record.get('id')!=ident or record.get('schema')!='night-factory-v9-draft/1':raise DraftError('INVALID_DRAFT')
    return record

def discover_projects(home=None):
    home=Path(home or Path.home())
    # Explicit, bounded developer roots; no repository contents are read.
    candidates=[home/'Projects',home/'projects',home/'Code',home/'code',home/'repos',home/'workspace',home/'dev']
    results=[{'id':'none','name':'Sin proyecto (por asignar)'}]
    seen=set()
    for base in candidates:
        if base.is_symlink() or not base.is_dir():continue
        for folder in sorted(base.iterdir(),key=lambda x:x.name.lower()):
            if len(results)>=81:return results
            if folder.is_symlink() or not folder.is_dir() or not (folder/'.git').exists():continue
            resolved=str(folder.resolve())
            if resolved in seen:continue
            seen.add(resolved)
            # ID is relative only; never allow writing through this value.
            results.append({'id':'p'+hashlib.sha256(resolved.encode('utf-8')).hexdigest()[:20],'name':folder.name,'path':resolved})
    return results
