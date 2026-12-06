#!/usr/bin/env python3
"""Night Factory Workflow 1.0: isolated durable two-stage execution using pinned V8.6.
No live NF installation changes; explicit model authorization required for network calls.
"""
from __future__ import annotations
import argparse, hashlib, json, os, shutil, sys, tempfile, time
from pathlib import Path
from datetime import datetime, timezone
import archived_v86 as v
import agent_tools as tools

SOURCE_SHA = '39fd119c78e87410a6e58542e1b8890916038f5bdf95158a0c354a01b75bc68b'
MODEL = 'opencode/deepseek-v4.1-flash-free'
DEFAULT_ROOT = Path.home()/'.local/share/night-factory/workflow-v1/data'
PACKAGE = Path(__file__).resolve().parent
MAX_MODEL_SECONDS = 14400

class Refuse(Exception): pass

def secure_root(root):
    root = Path(root).expanduser().absolute()
    if root.is_symlink(): raise Refuse('UNSAFE_ROOT_LINK')
    root.mkdir(parents=True,exist_ok=True,mode=0o700)
    if root.stat().st_mode & 0o077: raise Refuse('ROOT_NOT_PRIVATE_0700_REQUIRED')
    return root

def snapshot_source():
    source=PACKAGE/'archived_v86.py'
    if source.is_symlink() or hashlib.sha256(source.read_bytes()).hexdigest()!=SOURCE_SHA:
        raise Refuse('V86_SOURCE_HASH_MISMATCH')
    if v.ALLOWED_EGRESS_HOSTS!=frozenset({'opencode.ai','models.dev'}):
        raise Refuse('V86_EGRESS_POLICY_CHANGED')
    if not MODEL.startswith('opencode/') or not MODEL.endswith('-free'):
        raise Refuse('FREE_ONLY_POLICY')

def check_contract(src):
    spec=v.read_workflow(src)
    stages=spec['stages']
    if spec['version']!=4 or len(stages)!=2 or [s['role'] for s in stages]!=['developer','reviewer']:
        raise Refuse('ONLY_V4_DEVELOPER_REVIEWER_SUPPORTED')
    if not stages[0].get('validation',{}).get('acceptance_file'):
        raise Refuse('INDEPENDENT_ACCEPTANCE_REQUIRED')
    rev=stages[1]
    if {(o['name'],o['kind']) for o in rev['outputs']} != {('review.md','markdown'),('verdict.json','json')}:
        raise Refuse('STRICT_REVIEW_OUTPUT_CONTRACT_REQUIRED')
    return spec

def check_manifest(src):
    """For Control Center staged tasks, verify parent manifest if present."""
    parent=src.parent
    path=parent/'MANIFEST.json'
    if path.exists() or path.is_symlink():
        if path.is_symlink() or not v.regular_file(path):raise Refuse('INVALID_STAGING_MANIFEST')
        m=json.loads(path.read_text(encoding='utf-8'))
        if m.get('schema')!='night-factory-staging/1' or m.get('candidate_subdir')!=src.name:
            raise Refuse('STAGING_MANIFEST_MISMATCH')
        if m.get('execution_authorized') is not False or m.get('queue_published') is not False:
            raise Refuse('UNEXPECTED_STAGING_FLAGS')
        declared=m.get('files',[])
        if not isinstance(declared,list) or {r.get('name') for r in declared}!={p.name for p in src.iterdir()}:
            raise Refuse('STAGING_FILESET_MISMATCH')
        for row in declared:
            p=src/row['name']
            if v.digest(p)!=row.get('sha256') or p.stat().st_size!=row.get('bytes'):
                raise Refuse('STAGING_HASH_MISMATCH')

def task_path(root, task):
    if not v.SAFE_ID.fullmatch(task):raise Refuse('INVALID_TASK_ID')
    return root/'inbox'/task

def prepare(root,src,task):
    src=Path(src).expanduser().absolute()
    if src.is_symlink() or not src.is_dir():raise Refuse('UNSAFE_SOURCE')
    check_contract(src);check_manifest(src)
    inbox=root/'inbox';inbox.mkdir(exist_ok=True,mode=0o700)
    if inbox.is_symlink():raise Refuse('UNSAFE_INBOX')
    dest=task_path(root,task)
    if dest.exists() or dest.is_symlink():raise Refuse('TASK_ALREADY_PREPARED')
    with tempfile.TemporaryDirectory(prefix='.stage-',dir=inbox) as tmp:
        staged=Path(tmp)/task;staged.mkdir(mode=0o700)
        for p in src.iterdir():
            if p.is_symlink() or not v.regular_file(p):raise Refuse('UNSAFE_INPUT')
            (staged/p.name).write_bytes(p.read_bytes())
            (staged/p.name).chmod(0o600)
        check_contract(staged)
        os.rename(staged,dest)
    print('PREPARED',task,'AT',dest)

def check_state(root,task):
    src=task_path(root,task)
    spec=check_contract(src)
    state_file=root/'factory-state.json'
    if state_file.is_symlink():raise Refuse('UNSAFE_STATE_SYMLINK')
    state=json.loads(state_file.read_text()) if state_file.exists() else v.initial_state()
    if state.get('version')!=2:raise Refuse('STATE_VERSION_MISMATCH')
    sig=hashlib.sha256(json.dumps({'spec':spec,'inputs':{n:v.digest(src/n) for n in spec['inputs']}},sort_keys=True).encode()).hexdigest()
    entry=state['tasks'].get(task)
    if entry and entry.get('signature')!=sig:raise Refuse('TASK_SIGNATURE_MISMATCH')
    statuses={}
    for i,stage in enumerate(spec['stages']):
        sid=stage['id']
        dest=root/'factory-results'/task/sid
        stage_sig=hashlib.sha256((sig+':'+str(i)+':'+json.dumps(stage,sort_keys=True)).encode()).hexdigest()
        if dest.exists() or dest.is_symlink():
            v.assert_committed(dest,stage_sig)
            if entry and entry.get('stages',{}).get(sid,{}).get('status') not in ('completed',None):
                raise Refuse('COMMIT_STATE_CONFLICT')
            statuses[sid]='completed'
        else:
            st=entry.get('stages',{}).get(sid,{}).get('status','pending') if entry else 'pending'
            if st=='completed':raise Refuse('COMMIT_MISSING')
            statuses[sid]=st
    if all(s=='completed' for s in statuses.values()):
        review=root/'factory-results'/task/spec['stages'][1]['id']
        verdict=json.loads((review/'verdict.json').read_text(encoding='utf-8'))
        if not accepted_verdict(verdict,task):raise Refuse('REVIEW_NOT_ACCEPTED')
    return statuses

def accepted_verdict(verdict,task):
    # Accept only the original two fields or the matching task metadata observed
    # in the real committed review. Never accept findings or mismatched task IDs.
    return (v.valid_review_verdict(verdict) and verdict['verdict']=='pass'
            and verdict['findings']==[]
            and (set(verdict)=={'verdict','findings'}
                 or (set(verdict)=={'task','verdict','findings'} and verdict['task']==task)))

def publish_telemetry(root,task,sid,started,metrics):
    """Private, replace-only snapshot. Never store model event contents."""
    path=root/f'.telemetry-{task}-{sid}.json'
    fd,name=tempfile.mkstemp(prefix='.telemetry-',dir=root)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as fp:
            json.dump(dict(metrics,schema='nf-telemetry/1',task=task,stage=sid,
                           started_utc=started,updated_utc=datetime.now(timezone.utc).isoformat()),fp)
        os.replace(name,path)
    finally:
        if os.path.exists(name):os.unlink(name)

class RestrictedAgent:
    def __init__(self,root,task,binary,report):
        self.root=root;self.task=task;self.binary=binary;self.report=report
    def validate(self,work,test_file):
        return v.run_sandbox_tests(work,test_file)
    def __call__(self,task,sid,attempt,model,prompt,work):
        if task!=self.task or model!=MODEL or attempt!=0:
            return 'other',0,'UNAUTHORIZED_STAGE_MODEL_OR_RETRY'
        claim=self.root/f'.call-{task}-{sid}.json'
        if claim.is_symlink() or claim.exists():
            return 'other',0,'CALL_ALREADY_STARTED_NO_AUTO_RETRY'
        # Only one network attempt per stage, durable claim before connecting.
        started_utc=datetime.now(timezone.utc).isoformat()
        with claim.open('x',encoding='utf-8') as fp:
            os.fchmod(fp.fileno(),0o600)
            fp.write(json.dumps({'task':task,'stage':sid,'model':MODEL,'started_utc':started_utc})+'\n')
            fp.flush();os.fsync(fp.fileno())
        row={'stage':sid,'model':MODEL,'started':True}
        self.report['calls'].append(row)
        limited=prompt
        if sid==self.review_id:
            limited+='\nREVIEW RULE: Read only available inputs and prior outputs. No shell, subagents or external exploration. Write review.md and verdict.json only. The verdict.json object must contain exactly the keys verdict and findings, no metadata. Blocking defects require verdict fail and typed findings. If acceptable, verdict pass and findings must be an EMPTY list; optional suggestions go in review.md. Do not modify input files. STOP once both files are written.'
        start=time.monotonic()
        try:
            with v.egress_gateway() as gateway:
                cmd=v.agent_command(self.binary,work,MODEL,limited,gateway_dir=gateway)
                idx=cmd.index('run');cmd[idx+1:idx+1]=['--format','json']
                rc,seconds,raw,size,watch=tools.supervised_run(cmd,hard_seconds=MAX_MODEL_SECONDS,
                    telemetry_command=[sys.executable,'-B',str(Path(__file__).with_name('telemetry_writer.py')),str(self.root),task,sid,started_utc])
            row['watchdog']=watch
            ev=tools.summarize_events(raw)
            row.update({'exit_code':rc,'seconds':seconds,'tool_calls':ev['tool_calls'],
                        'tool_errors':ev['tool_errors'],'error_events':ev['error_events'],'output_bytes':size})
            if rc or not ev['tool_calls'] or ev['tool_errors'] or ev['error_events']:
                row['result']='FAIL';return 'other',seconds,(watch['stop_reason'] or 'MODEL_TIMEOUT') if rc==124 else 'MODEL_PROCESS_OR_TOOL_FAILURE'
            row['result']='PENDING_INDEPENDENT_GATE'
            return 'success',seconds,'MODEL_OUTPUT_PENDING_INDEPENDENT_GATE'
        except Exception:
            row['result']='FAIL';return 'other',round(time.monotonic()-start,2),'MODEL_ADAPTER_EXCEPTION'
    @property
    def review_id(self):
        return check_contract(task_path(self.root,self.task))['stages'][1]['id']

def run(root,task,authorize):
    before=check_state(root,task)
    if all(x=='completed' for x in before.values()):
        print('ALREADY_ACCEPTED',task,'(no model calls)');return 0
    if not authorize:raise Refuse('EXPLICIT_--authorize-real_REQUIRED')
    # Block unsafe restart following uncommitted call (no automatic retries).
    for sid,st in before.items():
        if st!='completed' and (root/f'.call-{task}-{sid}.json').exists():
            raise Refuse('PREVIOUS_CALL_MAY_HAVE_RUN: '+sid)
    binary=v.binary_path()
    ok,reason=v.sandbox_preflight()
    if not ok:raise Refuse('SANDBOX_PREFLIGHT: '+str(reason)[:100])
    report={'schema':'nf-stable-workflow/1','task':task,'calls':[], 'status':'STARTED'}
    v.MAX_ATTEMPTS=1
    v.select_models=lambda state,idx,tried:[MODEL] if MODEL not in tried else []
    a=RestrictedAgent(root,task,binary,report)
    rc=v.execute_queue(root=root,adapter=a,only_task=task)
    report['engine_exit_code']=rc
    try:report['stages']=check_state(root,task)
    except (Refuse,RuntimeError,ValueError) as e:report['verify_error']=str(e)[:180] if isinstance(e,Refuse) else type(e).__name__
    report['status']='PASS' if rc==0 and 'verify_error' not in report and len(report.get('stages',{}))==2 and all(s=='completed' for s in report['stages'].values()) else 'FAIL'
    out=root/(f'{task}-acceptance.json')
    if out.is_symlink():raise Refuse('REPORT_SYMLINK')
    with out.open('w') as f:os.fchmod(f.fileno(),0o600);json.dump(report,f,indent=2);f.write('\n')
    print('RESULT',report['status'],'REPORT',out)
    return 0 if report['status']=='PASS' else 2

def main(argv=None):
    ap=argparse.ArgumentParser(description='Night Factory isolated durable workflow 1.0; V8.6 engine unchanged')
    ap.add_argument('--root',type=Path,default=DEFAULT_ROOT)
    sub=ap.add_subparsers(dest='operation',required=True)
    p=sub.add_parser('prepare');p.add_argument('--source',required=True,type=Path);p.add_argument('--task',required=True)
    for command in ('status','verify','run'):
        p=sub.add_parser(command);p.add_argument('--task',required=True)
        if command=='run':p.add_argument('--authorize-real',action='store_true')
    args=ap.parse_args(argv)
    try:
        snapshot_source()
        root=secure_root(args.root)
        if args.operation=='prepare':prepare(root,args.source,args.task);return 0
        statuses=check_state(root,args.task)
        if args.operation in ('status','verify'):
            print(json.dumps({'task':args.task,'stages':statuses,'accepted':all(s=='completed' for s in statuses.values())},indent=2))
            return 0 if args.operation=='status' or all(s=='completed' for s in statuses.values()) else 2
        return run(root,args.task,args.authorize_real)
    except (Refuse,RuntimeError,ValueError,KeyError,FileNotFoundError) as exc:
        print('BLOCKED:',str(exc)[:180],file=sys.stderr);return 2
if __name__=='__main__':raise SystemExit(main())
