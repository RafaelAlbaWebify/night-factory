"""Explicit isolated *nonexecuting* materialization for V8.6-compatible plan subsets.

Does not import V8.6, call agents, or access V8.6 queues. Developer stages
are deliberately blocked until independent acceptance evidence is supplied.
"""
from __future__ import annotations
import hashlib, json, os, re, secrets
from datetime import datetime, timezone
from pathlib import Path
from draft_store import DraftError, check_root
from controlled_inputs import validate_inputs

STAGING_ROOT = Path.home()/'.local'/'share'/'night-factory-v9'/'staging'
SAFE_FILE=re.compile(r'^[A-Za-z][A-Za-z0-9_.-]{0,78}$')
SAFE_ID=re.compile(r'^[a-z0-9][a-z0-9_-]{1,48}$')
OUTPUT_TYPES={'json':'.json','markdown':'.md','python':'.py','text':None}
ROLES={'planner','developer','reviewer','writer','auditor'}
MAX_STAGES=8


def preview(plan):
    """Return safe, allowlisted metadata; no input or instruction contents disclosed."""
    if not isinstance(plan,dict) or plan.get('schema') not in ('night-factory-v9-plan/1','night-factory-v9-plan/2','night-factory-v9-plan/3') or plan.get('execution_authorized') is not False or plan.get('target_queue') is not None:
        raise ValueError('PLAN_NOT_SAFE')
    stages=plan.get('stages',[])
    if not isinstance(stages,list):raise ValueError('INVALID_STAGES')
    issues=[]
    def fail(code,scope):issues.append({'code':code,'scope':str(scope)[:48]})
    if not 1<=len(stages)<=MAX_STAGES:fail('STAGE_LIMIT','plan')
    try: supplied=validate_inputs(plan.get('input_files',[]))
    except DraftError: supplied=[];fail('INVALID_INPUTS','plan')
    inputs_by_name={entry['name']:entry for entry in supplied}
    outputs_seen={'brief.md',*inputs_by_name}; ids=set(); prior=set()
    clean=[]
    for i,stage in enumerate(stages):
        if not isinstance(stage,dict):fail('INVALID_STAGE',i);continue
        sid=stage.get('id');scope=sid if isinstance(sid,str) else str(i)
        if not isinstance(sid,str) or not SAFE_ID.fullmatch(sid) or sid in ids:fail('INVALID_STAGE_ID',scope);continue
        ids.add(sid)
        deps=stage.get('depends_on',[])
        if not isinstance(deps,list) or len(deps)!=len(set(str(x) for x in deps)) or any(not isinstance(d,str) or d not in prior for d in deps):fail('UNSUPPORTED_DEPENDENCIES',scope)
        # V8.6 stages run in sequence; a stage with explicit dependencies that
        # don't form a simple predecessor chain cannot be assumed equivalent.
        expected=[] if i==0 else [stages[i-1].get('id')]
        if deps != expected:fail('NONSEQUENTIAL_DEPENDENCY',scope)
        prior.add(sid)
        role=stage.get('role')
        if role not in ROLES:fail('ROLE_MISSING',scope)
        val=stage.get('validation')
        if role=='developer':
            if not isinstance(val,dict) or set(val)!={'test_file','acceptance_file'}:
                fail('INDEPENDENT_ACCEPTANCE_REQUIRED',scope)
            else:
                tf,af=val['test_file'],val['acceptance_file']
                available=inputs_by_name.get(af)
                if not isinstance(tf,str) or not tf.startswith('test_') or not tf.endswith('.py') or not isinstance(af,str) or not available or available['purpose']!='acceptance' or tf==af:
                    fail('INVALID_DEVELOPER_VALIDATION',scope)
        elif val is not None:fail('VALIDATION_ROLE_MISMATCH',scope)
        instructions=stage.get('instructions')
        if not isinstance(instructions,str) or not 20<=len(instructions)<=10000:fail('INSTRUCTIONS_LENGTH',scope)
        outputs=stage.get('typed_outputs')
        if not isinstance(outputs,list) or not 1<=len(outputs)<=8:
            fail('OUTPUTS_REQUIRED',scope);continue
        converted=[]
        for out in outputs:
            if not isinstance(out,dict) or set(out)!={'name','kind'}:fail('OUTPUT_INVALID',scope);continue
            name,kind=out['name'],out['kind']
            if not isinstance(name,str) or not SAFE_FILE.fullmatch(name) or name.startswith('.') or name in ('workflow.json','opencode.json') or name in outputs_seen or kind not in OUTPUT_TYPES or (OUTPUT_TYPES.get(kind) and not name.endswith(OUTPUT_TYPES[kind])):
                fail('OUTPUT_INVALID_OR_COLLIDING',scope);continue
            outputs_seen.add(name);converted.append({'name':name,'kind':kind})
        if role=='developer' and isinstance(val,dict) and set(val)=={'test_file','acceptance_file'}:
            tf=val['test_file']
            if not any(o['name']==tf and o['kind']=='python' for o in converted) or not any(o['kind']=='python' and o['name']!=tf for o in converted) or 'validation.json' in outputs_seen:
                fail('DEVELOPER_OUTPUTS_REQUIRED',scope)
            outputs_seen.add('validation.json')
        clean.append({'id':sid,'role':role,'instructions':instructions,'outputs':converted, 'validation':val})
    # Distinguish structural validity from any authorization to run.
    result={'schema':'night-factory-staging-preview/1','plan_id':str(plan.get('id',''))[:40], 'status':'READY_FOR_ISOLATED_STAGING' if not issues else 'BLOCKED','execution_authorized':False,'issues':issues,'stage_count':len(stages),'workflow_version':4,'files_to_stage':['workflow.json','brief.md',*[x['name'] for x in supplied]] if not issues else [], 'warning':'Staging is not approval, agent invocation or production readiness.'}
    return result


def _build_input(plan):
    sections=[('# '+str(plan['title']).replace('\x00','')),'','## Objetivo',str(plan['objective']),'','## Restricciones',str(plan['constraints']),'','## Criterios de aceptación',str(plan['acceptance']),'','## Nota','Este documento es una copia determinista del plan V9 para staging offline. No es una suite de pruebas independiente.']
    return ('\n'.join(sections)+'\n').encode('utf-8')


def stage(plan, root=None):
    report=preview(plan)
    if report['status']!='READY_FOR_ISOLATED_STAGING':raise DraftError('STAGING_BLOCKED')
    root=check_root(root or STAGING_ROOT)
    # Even though these files use the V8.6 schema, the package is always
    # outside the V8.6 queue and has a non-queue manifest in a parent folder.
    ident='stg-'+secrets.token_hex(12)
    parent=root/ident
    parent.mkdir(mode=0o700)
    task=parent/'candidate-task'
    task.mkdir(mode=0o700)
    supplied=validate_inputs(plan.get('input_files',[]))
    stages=[]
    for s in plan['stages']:
        row={'id':s['id'],'role':s['role'],'instructions':s['instructions'],'outputs':s['typed_outputs']}
        if s['role']=='developer':row['validation']={'runner':'unittest',**s['validation']}
        stages.append(row)
    spec={'version':4,'description':plan['objective'],'inputs':['brief.md',*[x['name'] for x in supplied]],'stages':stages}
    input_data=_build_input(plan)
    if not input_data.strip() or len(input_data)>1_000_000:raise DraftError('INPUT_SIZE')
    artifacts={'workflow.json':(json.dumps(spec,ensure_ascii=False,indent=2)+'\n').encode('utf-8'),'brief.md':input_data,**{x['name']:x['content'].encode('utf-8') for x in supplied}}
    try:
        for name,data in artifacts.items():
            fd=os.open(str(task/name),os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,'O_NOFOLLOW',0),0o600)
            with os.fdopen(fd,'wb') as stream:stream.write(data);stream.flush();os.fsync(stream.fileno())
        manifest={'schema':'night-factory-staging/1','id':ident,'plan_id':plan['id'],'created_utc':datetime.now(timezone.utc).isoformat(),'status':'STAGED_NOT_EXECUTABLE','execution_authorized':False,'queue_published':False,'candidate_subdir':'candidate-task','files':[{'name':name,'sha256':hashlib.sha256(data).hexdigest(),'bytes':len(data),'purpose':('acceptance' if any(x['name']==name and x['purpose']=='acceptance' for x in supplied) else 'input' if name!='workflow.json' else 'contract')} for name,data in artifacts.items()]}
        p=parent/'MANIFEST.json';p.write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');p.chmod(0o600)
        return {'schema':manifest['schema'],'id':ident,'plan_id':plan['id'],'status':manifest['status'],'execution_authorized':False,'queue_published':False,'files':manifest['files'],'path':str(parent)}
    except BaseException:
        import shutil
        shutil.rmtree(parent)
        raise
