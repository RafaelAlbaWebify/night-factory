#!/usr/bin/env python3
"""ONE real OpenCode model invocation; isolated ephemeral /work, no live Night Factory changes."""
from __future__ import annotations
import hashlib, json, os, re, signal, stat, subprocess, sys, tempfile, time, resource
from watchdog import ProgressWatch
from datetime import datetime, timezone
from pathlib import Path
import archived_v86 as v

MODEL = 'opencode/beam-free'
EXPECTED_SOURCE_SHA = '39fd119c78e87410a6e58542e1b8890916038f5bdf95158a0c354a01b75bc68b'
PROMPT = ("Create ONLY /work/hello.py using the edit/write tool. "
          "The file must contain a Python function greet(name) returning exactly "
          "'Hello, ' + name + '!'. No markdown, no shell commands, no tests. "
          "When finished briefly state what you did.")
ROOT = Path(__file__).resolve().parent
OUT = Path.home() / 'Downloads' / 'NIGHT_FACTORY_REAL_AGENT_010_REPORT.json'
TEST_EXPECTED = 'Hello, Night Factory!'

def check_source():
    p = ROOT / 'archived_v86.py'
    if p.is_symlink() or hashlib.sha256(p.read_bytes()).hexdigest() != EXPECTED_SOURCE_SHA:
        raise RuntimeError('ARCHIVED_SOURCE_INTEGRITY')
    if v.MODELS[0] != MODEL or v.ALLOWED_EGRESS_HOSTS != frozenset({'opencode.ai', 'models.dev'}):
        raise RuntimeError('ARCHIVED_POLICY_CHANGED')

def redact(s):
    s = re.sub(r'(?i)(authorization|api[_-]?key|token|password|secret|cookie)\s*[:=]\s*[^\s,;}]+',r'\1=[REDACTED]',str(s))
    s = re.sub(r'(?i)(bearer\s+)[^\s"\\]+',r'\1[REDACTED]',s)
    s = re.sub(r'(?i)(sk-[a-zA-Z0-9_-]{8,})', '[REDACTED]',s)
    s = re.sub(r'/home/[^/\s"\\]+', '/home/[USER]',s)
    return s[:360]

def status_path():
    t = Path.home() / '.local/share/mise/installs/opencode/2.2.6'
    exe = t / 'node_modules/.bin/opencode'
    if not exe.is_file() or not exe.resolve().is_relative_to(t.resolve()):
        raise RuntimeError('PINNED_OPENCODE_2_2_6_UNAVAILABLE')
    if not __import__('shutil').which('bwrap'):
        raise RuntimeError('BWRAP_MISSING')
    return exe

def run(cmd, limit):
    """Store output in disposable file; kill process group on timeout, no unbounded RAM."""
    started=time.monotonic()
    with tempfile.TemporaryFile(mode='w+b') as f:
        p=subprocess.Popen(cmd,stdout=f,stderr=subprocess.STDOUT, start_new_session=True,
                           preexec_fn=v.agent_restrictions, env={'PATH':'/usr/bin:/bin'})
        timed=False
        try:p.wait(timeout=limit)
        except subprocess.TimeoutExpired:
            timed=True
            try:os.killpg(p.pid,signal.SIGKILL)
            except ProcessLookupError:pass
            p.wait()
        f.seek(0,2); size=f.tell(); f.seek(0)
        data=f.read(min(size,2*1024*1024)).decode('utf-8','replace')
    return 124 if timed else p.returncode,round(time.monotonic()-started,2),data,size

def test_hello(data):
    """Independent acceptance, no importing or executing agent-written code."""
    import ast
    if not data or len(data)>10000: return False,'FILE_MISSING_OR_OVERSIZED'
    try:root=ast.parse(data,filename='hello.py')
    except SyntaxError:return False,'PYTHON_SYNTAX_INVALID'
    # Strictly permit only one function with one return of simple concatenation.
    if len(root.body)!=1 or not isinstance(root.body[0],ast.FunctionDef):return False,'UNEXPECTED_TOP_LEVEL'
    fn=root.body[0]
    if fn.name!='greet' or len(fn.args.args)!=1 or fn.args.args[0].arg!='name' or fn.decorator_list or fn.args.defaults or len(fn.body)!=1:
        return False,'UNEXPECTED_FUNCTION_SHAPE'
    stmt=fn.body[0]
    if not isinstance(stmt,ast.Return):return False,'UNEXPECTED_STATEMENT'
    try:
        compiled=compile(ast.Expression(stmt.value),'<independent-acceptance>','eval')
        # Avoid executing generated code; reject all nodes besides strings, name, and addition.
        for node in ast.walk(stmt.value):
            if not isinstance(node,(ast.BinOp,ast.Add,ast.Name,ast.Load,ast.Constant)) or (isinstance(node,ast.Constant) and not isinstance(node.value,str)):
                return False,'UNSAFE_EXPRESSION'
        result=eval(compiled,{'__builtins__':{}},{'name':'Night Factory'})
    except Exception:return False,'EXPRESSION_NOT_ACCEPTED'
    return (result==TEST_EXPECTED, 'PASS' if result==TEST_EXPECTED else 'WRONG_RESULT')

class TelemetryPublisher:
    """Best-effort IPC to an isolated writer; never wait on storage I/O."""
    def __init__(self,command):
        self.child=None
        if command:
            try:
                self.child=subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,bufsize=0,env={'PATH':'/usr/bin:/bin'})
                os.set_blocking(self.child.stdin.fileno(),False)
            except OSError:
                self.close()
    def send(self,row):
        if self.child is None:return
        try:
            data=(json.dumps(row)+'\n').encode()
            if len(data)<=512:os.write(self.child.stdin.fileno(),data)
        except OSError:
            pass
    def close(self):
        child=self.child
        self.child=None
        if child is None:return
        try:child.stdin.close()
        except OSError:pass
        # A short bounded opportunity for the final sample; no indefinite join.
        try:child.wait(timeout=.1)
        except subprocess.TimeoutExpired:
            try:child.kill()
            except OSError:pass
            # Reap normal SIGKILL exits, but never wait indefinitely for kernel I/O.
            try:child.wait(timeout=.2)
            except subprocess.TimeoutExpired:pass

def supervised_run(cmd, *, idle_seconds=900, hard_seconds=14400, warn_seconds=120, poll_seconds=0.25, telemetry_command=None, telemetry_interval=5):
    """Observe bounded JSON events without exposing contents or weakening isolation.
    A silent interval is uncertainty, not proof of deadlock.
    """
    watch=ProgressWatch(time.monotonic(),idle_seconds,hard_seconds,warn_seconds)
    last_publish = -float('inf')
    def publish(now, reason=None, finished=False):
        nonlocal last_publish
        if not telemetry_command or (not finished and now-last_publish<telemetry_interval): return
        last_publish=now
        publisher.send(dict(watch.summary(now,reason), elapsed_seconds=round(now-watch.started,2),
                           idle_limit=watch.idle, warning_limit=watch.warn, hard_limit=watch.hard,
                           finished=finished))
    # Silence is observable uncertainty; the emergency ceiling remains enforced.
    def restrictions():
        os.umask(0o077)
        resource.setrlimit(resource.RLIMIT_CORE,(0,0))
        resource.setrlimit(resource.RLIMIT_FSIZE,(8*1024*1024,8*1024*1024))
        resource.setrlimit(resource.RLIMIT_NOFILE,(256,256))
        resource.setrlimit(resource.RLIMIT_CPU,(hard_seconds+10,hard_seconds+12))
    with tempfile.TemporaryDirectory(prefix='nf-watch-') as td:
        path=Path(td)/'events'
        with path.open('wb') as out, path.open('rb') as reader:
            p=subprocess.Popen(cmd,stdout=out,stderr=subprocess.STDOUT,start_new_session=True,
                preexec_fn=restrictions,env={'PATH':'/usr/bin:/bin'})
            publisher=TelemetryPublisher(telemetry_command)
            stop=None
            remainder=b''
            try:
                while True:
                    data=reader.read(65536)
                    now=time.monotonic()
                    if data:
                        parts=(remainder+data).split(b'\n')
                        remainder=parts.pop()
                        for line in parts:watch.observe(line,now)
                        if len(remainder)>1024*1024:
                            stop='OUTPUT_LIMIT';break
                    if p.poll() is not None:
                        if data:continue
                        if remainder:watch.observe(remainder,now)
                        break
                    stop=watch.stop_reason(now)
                    if stop:break
                    publish(now,stop)
                    if not data:time.sleep(poll_seconds)
            finally:
                try:os.killpg(p.pid,signal.SIGKILL)
                except ProcessLookupError:pass
                p.wait()
                publish(time.monotonic(),stop,finished=True)
                publisher.close()
            size=path.stat().st_size
            with path.open('rb') as full:
                raw=full.read(8*1024*1024).decode('utf-8','replace')
            return (124 if stop else p.returncode,
                    round(time.monotonic()-watch.started,2),raw,size,
                    watch.summary(time.monotonic(),stop))

def summarize_events(raw):
    info={'json_events':0,'tool_calls':0,'tool_errors':0,'error_events':0,'tool_error_samples':[], 'output_bytes':len(raw.encode('utf-8','replace'))}
    for line in raw.splitlines():
        try: e=json.loads(line)
        except (ValueError,TypeError):continue
        if not isinstance(e,dict):continue
        info['json_events']+=1
        typ=str(e.get('type',''))
        part=e.get('part') if isinstance(e.get('part'),dict) else {}
        if typ == 'error':
            info['error_events']+=1
            if len(info['tool_error_samples'])<4:info['tool_error_samples'].append(redact(str(e.get('error',{}))))
        if typ in ('tool_use','tool-result','tool_result') or part.get('type')=='tool':
            info['tool_calls']+=1
            state=part.get('state') if isinstance(part.get('state'),dict) else {}
            if state.get('status')=='error' or part.get('isError') or e.get('isError'):
                info['tool_errors']+=1
                if len(info['tool_error_samples'])<4:
                    info['tool_error_samples'].append(redact(state.get('error') or part.get('error') or 'tool state error'))
    return info

def main():
    result={'schema':'night-factory-real-agent-010/1','created_utc':datetime.now(timezone.utc).isoformat(),
            'status':'BLOCKED','model':MODEL,'agent_invocations':0,
            'conditions':{'copied_archived_v86_only':True,'v86_live_files_touched':False,
                          'scheduled_jobs_touched':False,'auth_mounted':False,'paid_fallback':False,
                          'network_allowed_hosts':['opencode.ai','models.dev'],'workspace':'temporary'},
            'checks':{},'errors':[]}
    try:
        check_source();result['checks']['archived_source']='PASS'
        binary=status_path();result['checks']['pinned_binary_and_bwrap']='PASS'
        with tempfile.TemporaryDirectory(prefix='nf-real-agent-010-') as td:
            work=Path(td)/'work';work.mkdir(mode=0o700)
            (work/'opencode.json').write_text(json.dumps(v.RULES)+'\n',encoding='utf-8')
            # Never mount user's OpenCode authentication, even if it exists.
            os.environ['NIGHT_FACTORY_AUTH_FILE']='/nonexistent/NF_DO_NOT_MOUNT_AUTH'
            with v.egress_gateway() as gateway:
                cmd=v.agent_command(binary,work,MODEL,PROMPT,gateway_dir=gateway)
                idx=cmd.index('run')
                cmd[idx+1:idx+1]=['--format','json']
                # Preflight the same network namespace before the single model call.
                probe = ("import pathlib,socket; "
                         "assert not pathlib.Path('/etc/passwd').exists(); "
                         "assert pathlib.Path('/work/opencode.json').is_file(); "
                         "s=socket.socket();s.settimeout(1); "
                         "c=s.connect_ex(('1.1.1.1',443));s.close();"
                         "assert c!=0,'DIRECT_NETWORK_ALLOWED';print('SANDBOX_OK')")
                j=cmd.index('/usr/bin/python3')
                probe_cmd=cmd[:j]+['/usr/bin/python3','-I','-B','/gateway/bridge.py',
                                    '/usr/bin/python3','-I','-B','-c',probe]
                prc,_,pout,_=run(probe_cmd,15)
                if prc or 'SANDBOX_OK' not in pout:
                    raise RuntimeError('SANDBOX_PREFLIGHT_FAILED: '+redact(pout[-100:]))
                result['checks']['sandbox_disconnected_network']='PASS'
                result['checks']['sandbox_gateway_command']='PASS'
                # ONE model invocation; never retry or switch models automatically.
                result['agent_invocations']=1
                rc,seconds,raw,size=run(cmd,140)
            result['agent_exit_code']=rc; result['duration_seconds']=seconds
            result['events']=summarize_events(raw)
            result['captured_bytes']=size
            result['checks']['agent_process']='PASS' if rc==0 else 'FAIL'
            expected=work/'hello.py'
            names=sorted(x.name for x in work.iterdir())
            result['workspace_files']=names
            result['checks']['files_confined']='PASS' if names in [['hello.py','opencode.json'],['opencode.json']] else 'FAIL'
            if expected.is_file() and not expected.is_symlink():
                data=expected.read_text(encoding='utf-8',errors='replace')
                good,reason=test_hello(data)
                result['checks']['independent_acceptance']='PASS' if good else 'FAIL'
                result['independent_acceptance_detail']=reason
                result['hello_sha256']=hashlib.sha256(data.encode()).hexdigest()
            else:result['checks']['independent_acceptance']='FAIL';result['independent_acceptance_detail']='hello.py missing'
            result['checks']['no_agent_tool_errors']='PASS' if not (result['events']['tool_errors'] or result['events']['error_events']) else 'FAIL'
            result['status']='PASS' if (rc==0 and result['checks']['independent_acceptance']=='PASS' and result['checks']['no_agent_tool_errors']=='PASS' and result['checks']['files_confined']=='PASS') else 'FAIL'
            if result['status'] !='PASS':
                result['diagnosis']=('AGENT_TOOL_ERROR' if result['events']['tool_errors'] else
                                     'AGENT_ERROR_EVENT' if result['events']['error_events'] else
                                     'MODEL_OR_CLI_ERROR' if rc else 'MISSING_OR_INVALID_OUTPUT')
                # Keep only very short final CLI hints; do not dump model text or credentials.
                if not result['events']['json_events']:
                    result['cli_hint']=redact(raw[-350:])
    except Exception as exc:
        result['errors'].append(redact(type(exc).__name__+': '+str(exc)))
    finally:
        OUT.parent.mkdir(parents=True,exist_ok=True)
        OUT.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        try: OUT.chmod(0o600)
        except OSError:pass
        print('RESULT:',result['status'])
        print('MODEL:',MODEL,'INVOCATIONS:',result['agent_invocations'])
        print('CHECKS:',result['checks'])
        print('REPORT:',OUT)
        if result.get('diagnosis'):print('DIAGNOSIS:',result['diagnosis'])
    return 0 if result['status']=='PASS' else 1
if __name__=='__main__':sys.exit(main())
