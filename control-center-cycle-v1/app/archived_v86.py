#!/usr/bin/env python3
"""Night Factory v8.3 -- fail-closed validated software workflows with OpenCode V2.

A deliberately constrained first slice of Software Factory:
- staged planning, drafting code, independent review;
- NO execution of generated code or external commands by the model;
- model failover, conservative shared-quota probing, resume, atomic commits;
- separate v2 workflow files, keeps v1 queue and results untouched.
OpenCode runs without direct network; an exact-hostname CONNECT-only gateway mediates egress. Scheduled execution requires a separately approved, hash-pinned, expiring task; never put secrets in task inputs.
"""
import argparse
import errno
import stat
import ast
import resource
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import socket
import socketserver
import selectors
import threading
import ipaddress
from contextlib import contextmanager
import time
from datetime import datetime, timedelta, timezone

HOME = Path.home()
BASE = HOME / 'ai-lab'
ROOT = BASE / 'night-queue'
INBOX = ROOT / 'inbox'
RESULTS = ROOT / 'factory-results'
STATE = ROOT / 'factory-state.json'
SCRIPT = BASE / 'bin' / 'night_runner.py'
UNIT_DIR = HOME / '.config/systemd/user'
SERVICE = UNIT_DIR / 'night-pilot.service'
TIMER = UNIT_DIR / 'night-pilot.timer'
SCHEDULE_POLICY = ROOT / 'schedule-policy.json'
MODELS = [
    'opencode/beam-free',
    'opencode/deepseek-v4.1-flash-free',
    'opencode/glm-5.3-flash-free',
    'opencode/nemotron-3.5-super-vl-free',
    'opencode/mimo-v2.6-flash-free',
    'opencode/iceman-free',
    'opencode/longcat-2.5-free',
    'opencode/flint-40b-free',
    'opencode/nemotron-3.5-lightning-free',
]
MODEL_SET = set(MODELS)
RULES = {'$schema': 'https://opencode.ai/config.json', 'permissions': [
    {'action': '*', 'resource': '*', 'effect': 'deny'},
    {'action': 'read', 'resource': '*', 'effect': 'allow'},
    {'action': 'glob', 'resource': '*', 'effect': 'allow'},
    {'action': 'grep', 'resource': '*', 'effect': 'allow'},
    {'action': 'edit', 'resource': '*', 'effect': 'allow'},
    {'action': 'external_directory', 'resource': '*', 'effect': 'deny'},
    {'action': 'shell', 'resource': '*', 'effect': 'deny'},
    {'action': 'execute', 'resource': '*', 'effect': 'deny'},
    {'action': 'subagent', 'resource': '*', 'effect': 'deny'},
]}
SAFE_ID = re.compile(r'^[a-z0-9][a-z0-9_-]{1,48}$')
SAFE_FILE = re.compile(r'^[A-Za-z][A-Za-z0-9_.-]{0,78}$')
TIMEOUT = 240
MAX_ATTEMPTS = 5
COOLDOWN_SECONDS = 60 * 60
TEST_TIMEOUT = 45
TEST_MEMORY = 768 * 1024 * 1024
AGENT_MAX_OUTPUT = 2 * 1024 * 1024
AGENT_AUTH = HOME / ".local/share/opencode/auth.json"
ALLOWED_EGRESS_HOSTS = frozenset({"opencode.ai", "models.dev"})
EGRESS_PORT = 443
PROXY_PORT = 3128


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def timestamp():
    return time.time()


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def atomic_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.new')
    if path.is_symlink() or tmp.is_symlink():
        raise RuntimeError('Unsafe state path: ' + str(path))
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    os.replace(tmp, path)


def regular_file(path, max_bytes=1_000_000):
    return path.is_file() and not path.is_symlink() and 0 < path.stat().st_size <= max_bytes


def valid_filename(name):
    return isinstance(name, str) and bool(SAFE_FILE.fullmatch(name)) and not name.startswith('.') and name not in ('opencode.json', 'workflow.json')


def read_workflow(folder):
    if folder.is_symlink() or not folder.is_dir() or not SAFE_ID.fullmatch(folder.name):
        raise ValueError('Unsafe task folder: ' + str(folder))
    path = folder / 'workflow.json'
    if not regular_file(path):
        raise ValueError('Missing/unsafe workflow.json: ' + str(folder))
    spec = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(spec, dict) or set(spec) != {'version', 'description', 'inputs', 'stages'} or spec['version'] not in (2, 3, 4):
        raise ValueError(folder.name + ': workflow schema invalid')
    inputs, stages = spec['inputs'], spec['stages']
    if not isinstance(inputs, list) or not inputs or len(inputs) > 12 or not all(valid_filename(x) for x in inputs) or len(inputs) != len(set(inputs)):
        raise ValueError('Invalid input filenames')
    if not isinstance(stages, list) or not 1 <= len(stages) <= 8:
        raise ValueError('Expected 1..8 stages')
    allowed = {'workflow.json', *inputs}
    if set(p.name for p in folder.iterdir()) != allowed:
        raise ValueError('Unexpected files in task: ' + folder.name)
    if not all(regular_file(folder / x) for x in inputs):
        raise ValueError('Unsafe or empty input files')
    prior_outputs = set(inputs)
    stage_ids = []
    for s in stages:
        if not isinstance(s, dict) or set(s) not in ({'id', 'role', 'instructions', 'outputs'}, {'id', 'role', 'instructions', 'outputs', 'validation'}):
            raise ValueError('Invalid stage schema')
        sid = s['id']
        if not isinstance(sid, str) or not SAFE_ID.fullmatch(sid) or sid in stage_ids:
            raise ValueError('Invalid/duplicate stage id')
        stage_ids.append(sid)
        if s['role'] not in ('planner', 'developer', 'reviewer', 'writer', 'auditor'):
            raise ValueError('Unsupported role')
        if not isinstance(s['instructions'], str) or not 20 <= len(s['instructions']) <= 10000:
            raise ValueError('Instructions must be 20..10000 characters')
        validation = s.get('validation')
        if validation is not None:
            if spec['version'] not in (3, 4) or s['role'] != 'developer' or not isinstance(validation, dict) or set(validation) not in ({'runner', 'test_file'}, {'runner', 'test_file', 'acceptance_file'}) or validation['runner'] != 'unittest' or not valid_filename(validation['test_file']) or not validation['test_file'].startswith('test_') or not validation['test_file'].endswith('.py'):
                raise ValueError('Invalid V3 test validation spec')
        if validation is not None and 'acceptance_file' in validation:
            af = validation['acceptance_file']
            if spec['version'] != 4 or not valid_filename(af) or not af.startswith('test_') or not af.endswith('.py') or af not in inputs or af == validation['test_file']:
                raise ValueError('V4 acceptance suite must be a distinct immutable task input')
        if spec['version'] == 4 and s['role'] == 'developer' and (validation is None or 'acceptance_file' not in validation):
            raise ValueError('V4 developers require independent acceptance tests')
        outputs = s['outputs']
        if not isinstance(outputs, list) or not 1 <= len(outputs) <= 8:
            raise ValueError('Expected 1..8 output files')
        names = []
        for o in outputs:
            if not isinstance(o, dict) or set(o) != {'name', 'kind'}:
                raise ValueError('Invalid output specification')
            name = o['name']
            if not valid_filename(name) or name in prior_outputs or name in names:
                raise ValueError('Overlapping or invalid output: ' + str(name))
            if o['kind'] not in ('json', 'markdown', 'text', 'python'):
                raise ValueError('Unsupported output kind')
            if o['kind'] == 'json' and not name.endswith('.json'):
                raise ValueError('JSON extension required')
            if o['kind'] == 'markdown' and not name.endswith('.md'):
                raise ValueError('Markdown extension required')
            if o['kind'] == 'python' and not name.endswith('.py'):
                raise ValueError('Python extension required')
            names.append(name)
        if validation is not None:
            if validation['test_file'] not in names or not any(o['kind']=='python' and o['name'] != validation['test_file'] for o in outputs) or 'validation.json' in prior_outputs or 'validation.json' in names:
                raise ValueError('Validation needs generated Python source and test, and reserved validation.json')
            names.append('validation.json')
        prior_outputs.update(names)
    return spec


def verify_output(path, kind):
    if not regular_file(path):
        return False, 'missing/unsafe/empty output: ' + path.name
    try:
        data = path.read_text(encoding='utf-8')
        if not data.strip():
            return False, 'blank output: ' + path.name
        if kind == 'json':
            json.loads(data)
        elif kind == 'markdown' and not any(line.startswith('# ') for line in data.splitlines()):
            return False, 'missing markdown title: ' + path.name
        elif kind == 'python':
            import ast
            ast.parse(data, filename=path.name)
    except (ValueError, SyntaxError, UnicodeError) as exc:
        return False, f'{path.name}: {type(exc).__name__}: {str(exc)[:100]}'
    return True, 'structural validation only'


def classify(msg):
    low = msg.lower()
    if re.search(r'not available in your country|region not supported|not available in your region', low):
        return 'region'
    if re.search(r'429|rate.?limit|quota|too many requests|resource_exhausted|usage limit', low):
        if re.search(r'(account|organization|all models|shared|subscription).{0,65}(quota|limit)|(?:quota|limit).{0,65}(account|organization|all models|shared|subscription)', low):
            return 'shared_quota'
        return 'quota'
    if re.search(r'502|503|504|temporarily unavailable|overloaded|connection reset|network error|timeout', low):
        return 'transient'
    return 'other'


def binary_path():
    """Use the pinned OpenCode executable, never the mutable mise shim.

    systemd's ProtectHome=read-only prevents mise's lazy shim regeneration.
    Executing the exact pinned package entrypoint avoids that implicit write.
    An explicitly configured path must resolve to the same pinned installation.
    """
    pinned = HOME / '.local/share/mise/installs/opencode/2.2.6'
    entry = pinned / 'node_modules/.bin/opencode'
    if not entry.is_file():
        raise RuntimeError('Pinned OpenCode 2.2.6 entrypoint is missing: ' + str(entry))
    resolved_pinned = pinned.resolve(strict=True)
    configured = os.getenv('OPENCODE_BIN')
    if configured:
        supplied = Path(configured)
        if not supplied.is_absolute():
            raise RuntimeError('OPENCODE_BIN must be an absolute pinned executable')
        target = supplied.resolve(strict=True)
        if not target.is_relative_to(resolved_pinned):
            raise RuntimeError('OPENCODE_BIN resolves outside pinned OpenCode 2.2.6 installation')
        path = supplied
    else:
        path = entry
    # Invoke the resolved package binary: no PATH lookup, mise shim or lazy install.
    target = path.resolve(strict=True)
    # OpenCode's Bun runtime may create logs even for --version. Under
    # ProtectHome=read-only its default XDG data path is deliberately unwritable.
    # Keep this harmless version probe in disposable state under the sole
    # systemd-approved ReadWritePaths, never relax HOME protection.
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='nf-opencode-version-', dir=ROOT) as temp_dir:
        probe_root = Path(temp_dir)
        env = os.environ.copy()
        for key, name in (('XDG_DATA_HOME', 'data'),
                          ('XDG_CACHE_HOME', 'cache'),
                          ('XDG_STATE_HOME', 'state'),
                          ('XDG_CONFIG_HOME', 'config')):
            location = probe_root / name
            location.mkdir(mode=0o700)
            env[key] = str(location)
        # The package's global user config/auth is neither needed nor writable
        # for the version check. Isolate HOME for this probe as well.
        probe_home = probe_root / 'home'
        probe_home.mkdir(mode=0o700)
        env['HOME'] = str(probe_home)
        check = subprocess.run([str(target), '--version'], capture_output=True,
                               text=True, timeout=15, env=env)
    if check.returncode or '2.2.6' not in (check.stdout + check.stderr):
        raise RuntimeError('Expected OpenCode 2.2.6; found ' + (check.stdout + check.stderr)[:180])
    return str(target)


# This bridge runs INSIDE the networkless Bubblewrap namespace. It has no network
# path to the host beyond the one AF_UNIX socket deliberately mounted into /gateway.
# It does not implement an outbound HTTP proxy itself; policy lives on the host.
BRIDGE_SOURCE = r"""
import os, socket, socketserver, subprocess, sys, threading, shutil
class Bridge(socketserver.BaseRequestHandler):
    def handle(self):
        upstream = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            upstream.settimeout(15)
            upstream.connect('/gateway/proxy.sock')
            self.request.settimeout(None)
            upstream.settimeout(None)
            def relay(src, dst):
                try:
                    while True:
                        data=src.recv(65536)
                        if not data: break
                        dst.sendall(data)
                except (OSError, ConnectionError): pass
                finally:
                    try: dst.shutdown(socket.SHUT_WR)
                    except OSError: pass
            t=threading.Thread(target=relay,args=(self.request,upstream),daemon=True)
            t.start()
            relay(upstream,self.request)
            t.join(timeout=2)
        except OSError: pass
        finally: upstream.close()
class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address=True
    daemon_threads=True
with Server(('127.0.0.1', 3128),Bridge) as srv:
    thread=threading.Thread(target=srv.serve_forever,daemon=True)
    thread.start()
    p=subprocess.Popen(sys.argv[1:])
    try: sys.exit(p.wait())
    finally:
        srv.shutdown()
"""


def parse_connect_line(raw):
    """Validate exact hostname and TCP/443; deny all other HTTP methods."""
    if len(raw)>8192 or b'\r\n\r\n' not in raw:
        raise ValueError('invalid headers')
    head = raw.split(b'\r\n',1)[0]
    parts=head.split(b' ')
    if len(parts)!=3 or parts[0]!=b'CONNECT' or parts[2]!=b'HTTP/1.1':
        raise ValueError('CONNECT-only policy')
    target=parts[1]
    try: name=target.decode('ascii')
    except UnicodeDecodeError: raise ValueError('invalid hostname')
    if name.count(':') != 1:
        raise ValueError('invalid target')
    host, port=name.split(':')
    if port!='443' or host not in ALLOWED_EGRESS_HOSTS:
        raise ValueError('destination denied')
    return host


class EgressHandler(socketserver.BaseRequestHandler):
    def handle(self):
        conn=self.request
        conn.settimeout(10)
        header=b''
        try:
            while b'\r\n\r\n' not in header and len(header)<=8192:
                part=conn.recv(min(2048,8193-len(header)))
                if not part: break
                header+=part
            host=parse_connect_line(header)
            addrs=socket.getaddrinfo(host, EGRESS_PORT, type=socket.SOCK_STREAM)
            # Reject loopback, private, link-local, reserved and non-global answers.
            candidates=[a for a in addrs if ipaddress.ip_address(a[4][0]).is_global]
            if not candidates:
                raise ValueError('no public destination address')
            upstream=None
            for af,kind,proto,canon,sockaddr in candidates:
                try:
                    upstream=socket.socket(af,kind,proto)
                    upstream.settimeout(8)
                    upstream.connect(sockaddr)
                    break
                except OSError:
                    if upstream: upstream.close()
                    upstream=None
            if upstream is None:
                raise OSError('upstream unavailable')
            with upstream:
                conn.sendall(b'HTTP/1.1 200 Connection Established\r\n\r\n')
                # If client attached TLS bytes to CONNECT, forward them intact.
                extra=header.split(b'\r\n\r\n',1)[1]
                if extra: upstream.sendall(extra)
                conn.settimeout(None); upstream.settimeout(None)
                with selectors.DefaultSelector() as selector:
                    selector.register(conn,selectors.EVENT_READ,upstream)
                    selector.register(upstream,selectors.EVENT_READ,conn)
                    while True:
                        events=selector.select(timeout=120)
                        if not events: break
                        for key,_ in events:
                            data=key.fileobj.recv(65536)
                            if not data: return
                            key.data.sendall(data)
        except (ValueError, OSError):
            try: conn.sendall(b'HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n')
            except OSError: pass


class EgressServer(socketserver.ThreadingUnixStreamServer):
    daemon_threads=True


@contextmanager
def egress_gateway():
    """A private, short-lived Unix gateway. No privilege or host firewall change."""
    with tempfile.TemporaryDirectory(prefix='nf7-egress-') as td:
        directory=Path(td)
        os.chmod(directory,0o700)
        bridge=directory/'bridge.py'
        bridge.write_text(BRIDGE_SOURCE,encoding='utf-8')
        bridge.chmod(0o400)
        address=str(directory/'proxy.sock')
        # AF_UNIX sun_path is usually limited to 107 bytes.
        if len(os.fsencode(address))>100:
            raise RuntimeError('gateway path too long')
        with EgressServer(address,EgressHandler) as server:
            os.chmod(address,0o600)
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try: yield directory
            finally:
                server.shutdown()
                thread.join(timeout=4)


def agent_command(binary, folder, model=None, prompt=None, gateway_dir=None):
    """No direct network is possible. Refuse to build command without gateway."""
    if gateway_dir is None or not Path(gateway_dir,'proxy.sock').is_socket():
        raise RuntimeError('Egress gateway required: fail closed')
    bwrap=shutil.which('bwrap')
    if not bwrap: raise RuntimeError('Bubblewrap missing: refusing agent execution')
    folder=Path(folder)
    if folder.is_symlink() or not folder.is_dir(): raise RuntimeError('Unsafe workspace')
    folder=folder.resolve(strict=True)
    binary=Path(binary).resolve(strict=True)
    install=HOME/'.local/share/mise/installs/opencode/2.2.6'
    if not install.is_dir(): raise RuntimeError('Pinned OpenCode installation unavailable')
    install=install.resolve(strict=True)
    if not binary.is_relative_to(install): raise RuntimeError('Unexpected binary path')
    entry='/opt/opencode/'+binary.relative_to(install).as_posix()
    cmd=[bwrap,'--die-with-parent','--new-session','--unshare-all',
         '--clearenv','--tmpfs','/','--dir','/work','--dir','/tmp',
         '--dir','/home','--dir','/home/agent','--dir','/opt',
         '--dir','/etc','--dir','/proc','--dir','/dev',
         '--dir','/state','--dir','/state/opencode','--dir','/gateway']
    for path in ('/usr','/lib','/lib64','/bin','/sbin'):
        if Path(path).exists(): cmd+=['--ro-bind',path,path]
    for path in ('/etc/ssl','/etc/nsswitch.conf','/etc/gai.conf',
                 '/etc/pki','/etc/ca-certificates'):
        if Path(path).exists(): cmd+=['--ro-bind',path,path]
    # No resolv.conf or /etc/hosts: the child cannot use host DNS directly.
    cmd+=['--ro-bind',str(install),'/opt/opencode',
          '--ro-bind',str(gateway_dir),'/gateway',
          '--bind',str(folder),'/work','--tmpfs','/tmp',
          '--proc','/proc','--dev','/dev']
    auth=Path(os.environ.get('NIGHT_FACTORY_AUTH_FILE',str(AGENT_AUTH)))
    if auth.exists() or auth.is_symlink():
        if auth.is_symlink() or not auth.is_file() or auth.stat().st_size>128*1024:
            raise RuntimeError('Unsafe auth file')
        if auth.stat().st_mode & 0o077:
            raise RuntimeError('Credential file permissions must be 0600')
        cmd+=['--ro-bind',str(auth.resolve(strict=True)),'/state/opencode/auth.json']
    proxy='http://127.0.0.1:3128'
    cmd+=['--chdir','/work',
          '--setenv','HOME','/home/agent',
          '--setenv','XDG_CONFIG_HOME','/home/agent/.config',
          '--setenv','XDG_CACHE_HOME','/tmp/cache',
          '--setenv','XDG_DATA_HOME','/state',
          '--setenv','XDG_STATE_HOME','/tmp/state',
          '--setenv','TMPDIR','/tmp',
          '--setenv','PATH','/usr/bin:/bin',
          '--setenv','LANG','C.UTF-8',
          '--setenv','HTTPS_PROXY',proxy,
          '--setenv','HTTP_PROXY',proxy,
          '--setenv','ALL_PROXY',proxy,
          '--setenv','https_proxy',proxy,
          '--setenv','http_proxy',proxy,
          '--setenv','NODE_USE_ENV_PROXY','1',
          '--setenv','NO_PROXY','',
          '--setenv','no_proxy','',
          '--setenv','NO_COLOR','1']
    program=[entry,'--version'] if model is None else [entry,'run','--standalone','--archived','--model',model,prompt]
    cmd+=['/usr/bin/python3','-I','-B','/gateway/bridge.py',*program]
    return cmd


def agent_restrictions():
    os.umask(0o077)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_FSIZE, (8 * 1024 * 1024, 8 * 1024 * 1024))
    resource.setrlimit(resource.RLIMIT_NOFILE, (256, 256))
    resource.setrlimit(resource.RLIMIT_CPU, (TIMEOUT + 10, TIMEOUT + 12))


def run_agent_process(command, timeout):
    """Bound output size and wall time, kill the entire process group."""
    started = time.monotonic()
    with tempfile.TemporaryFile(mode='w+b') as out:
        proc = subprocess.Popen(command, stdout=out, stderr=subprocess.STDOUT,
                                start_new_session=True, preexec_fn=agent_restrictions,
                                env={'PATH': '/usr/bin:/bin'})
        timeout_hit = False
        try:
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timeout_hit = True
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait()
        out.seek(0, os.SEEK_END)
        length = out.tell()
        out.seek(max(0, length - AGENT_MAX_OUTPUT))
        tail = out.read().decode('utf-8', errors='replace')[-1800:]
    return (124 if timeout_hit else proc.returncode), round(time.monotonic()-started, 1), tail


def run_model(binary, model, prompt, folder):
    with egress_gateway() as gateway:
        cmd=agent_command(binary, folder, model, prompt, gateway_dir=gateway)
        rc,seconds,detail=run_agent_process(cmd,TIMEOUT)
    if rc==124: return 'transient',seconds,'sandboxed model timeout'
    if rc: return classify(detail),seconds,detail[-500:].replace('\n',' ')
    return 'success',seconds,''


def agent_sandbox_smoke():
    """Exercise real disconnected network, blocked CONNECT, writable stage, CLI."""
    binary=binary_path()
    with tempfile.TemporaryDirectory(prefix='nf7-smoke-') as td:
        work=Path(td)
        (work/'check.txt').write_text('before')
        with egress_gateway() as gateway:
            cmd=agent_command(binary,work,gateway_dir=gateway)
            rc,_,tail=run_agent_process(cmd,25)
            if rc: raise RuntimeError('OpenCode isolated --version: '+tail[-300:])
            probe="import socket,pathlib\nassert not pathlib.Path('/home/agent/.ssh').exists()\nassert not pathlib.Path('/etc/passwd').exists()\nassert pathlib.Path('/work/check.txt').read_text()=='before'\npathlib.Path('/work/probe.txt').write_text('ok')\n# Direct TCP is impossible in an unshared network namespace.\ns=socket.socket(); s.settimeout(1)\ntry: s.connect(('1.1.1.1',443))\nexcept OSError: pass\nelse: raise AssertionError('direct egress succeeded')\ns.close()\n# The namespace-local CONNECT bridge must deny unknown destinations.\nc=socket.create_connection(('127.0.0.1',3128),timeout=3)\nc.sendall(b'CONNECT example.com:443 HTTP/1.1\\r\\nHost: example.com:443\\r\\n\\r\\n')\ndata=c.recv(4096)\nassert b'403 Forbidden' in data, repr(data)\nc.close()\nprint('EGRESS_GATE_OK')\n"
            # Replace only the wrapper argv's program, not the namespace policy.
            cut=cmd.index('/usr/bin/python3')
            cmd=cmd[:cut]+['/usr/bin/python3','-I','-B','/gateway/bridge.py',
                           '/usr/bin/python3','-I','-B','-c',probe]
            rc,_,tail=run_agent_process(cmd,20)
            if rc or 'EGRESS_GATE_OK' not in tail:
                raise RuntimeError('Negative egress probe failed: '+tail[-500:])
        if (work/'probe.txt').read_text()!='ok':
            raise RuntimeError('Sandbox work mount failed')
    return 'Direct networking denied; approved gateway required; external CONNECT denied; CLI runs isolated'


def sandbox_command(bwrap, work, python_path, args):
    """Run code RO at /work; private writable /tmp, no host HOME or network."""
    work = Path(work).resolve(strict=True)
    if not work.is_dir():
        raise ValueError('Sandbox workspace is not a directory')
    # An isolated root: only runtime paths, no /etc, host home or project dirs.
    cmd = [bwrap, '--die-with-parent', '--new-session', '--unshare-all',
           '--clearenv', '--tmpfs', '/', '--dir', '/work', '--dir', '/tmp',
           '--dir', '/home', '--dir', '/proc', '--dir', '/dev']
    for d in ('/usr', '/lib', '/lib64', '/bin', '/sbin'):
        if Path(d).exists():
            cmd.extend(['--ro-bind', d, d])
    cmd.extend(['--proc', '/proc', '--dev', '/dev',
                '--ro-bind', str(work), '/work', '--tmpfs', '/tmp',
                '--chdir', '/work', '--setenv', 'HOME', '/tmp',
                '--setenv', 'TMPDIR', '/tmp', '--setenv', 'PYTHONDONTWRITEBYTECODE', '1',
                '--setenv', 'PYTHONPATH', '/work', '--setenv', 'PATH', '/usr/bin:/bin',
                '--setenv', 'LANG', 'C.UTF-8',
                python_path, *args])
    return cmd


def test_restrictions():
    resource.setrlimit(resource.RLIMIT_CPU, (TEST_TIMEOUT + 2, TEST_TIMEOUT + 3))
    resource.setrlimit(resource.RLIMIT_AS, (TEST_MEMORY, TEST_MEMORY))
    resource.setrlimit(resource.RLIMIT_FSIZE, (2 * 1024 * 1024, 2 * 1024 * 1024))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.umask(0o077)


def isolated_command(work, args, timeout=TEST_TIMEOUT):
    """All subprocess output capped; kill process group on timeout."""
    bwrap = shutil.which('bwrap')
    if not bwrap:
        raise RuntimeError('bwrap missing')
    cmd = sandbox_command(bwrap, work, '/usr/bin/python3', args)
    with tempfile.TemporaryFile(mode='w+t', encoding='utf-8') as out:
        proc = subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT,
                                start_new_session=True, preexec_fn=test_restrictions,
                                text=True)
        timed_out = False
        try:
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait()
        out.seek(0, os.SEEK_END)
        length = out.tell()
        out.seek(max(0, length - 16000))
        detail = out.read()[-14000:]
        return (124 if timed_out else proc.returncode), detail, timed_out


def sandbox_preflight():
    """Real positive and negative isolation checks (no model calls)."""
    if not shutil.which('bwrap'):
        return False, 'bubblewrap (bwrap) not available; generated tests prohibited.'
    with tempfile.TemporaryDirectory(prefix='factory-sandbox-check-') as td:
        work = Path(td) / 'input'
        work.mkdir()
        (work / 'probe.txt').write_text('sandbox marker', encoding='utf-8')
        # This file is deliberately outside the RO /work mount.
        (Path(td) / 'host-secret.txt').write_text('PRIVATE_HOST_MARKER', encoding='utf-8')
        probe = r"""import errno, os, pathlib, socket, tempfile
assert pathlib.Path('/work/probe.txt').read_text() == 'sandbox marker'
assert pathlib.Path('/home').is_dir() and list(pathlib.Path('/home').iterdir()) == []
assert not pathlib.Path('/etc/passwd').exists(), 'host /etc exposed'
assert not pathlib.Path('/work/../host-secret.txt').exists(), 'outside work exposed'
try:
    pathlib.Path('/work/probe.txt').write_text('tampered')
except OSError as exc:
    assert exc.errno in (errno.EROFS, errno.EACCES, errno.EPERM), repr(exc)
else:
    raise AssertionError('/work writable')
with tempfile.NamedTemporaryFile(dir='/tmp') as fh:
    fh.write(b'private writable temp')
    fh.flush()
    assert pathlib.Path(fh.name).read_bytes() == b'private writable temp'
# A new net namespace has no usable external network route.
with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
    sock.settimeout(0.3)
    try:
        sock.connect(('1.1.1.1', 443))
    except OSError:
        pass
    else:
        raise AssertionError('network unexpectedly reachable')
print('SANDBOX_OK')
"""
        try:
            rc, output, timed_out = isolated_command(work, ['-I', '-B', '-c', probe], timeout=8)
        except (OSError, RuntimeError, ValueError) as exc:
            return False, f'Bubblewrap self-check failed: {exc}'
        if rc != 0 or 'SANDBOX_OK' not in output.splitlines():
            return False, 'Bubblewrap isolation unavailable: ' + output[-800:].replace('\n', ' ')
        if (work / 'probe.txt').read_text() != 'sandbox marker':
            return False, 'Host input changed during probe'
    return True, 'Bubblewrap: RO /work, RW private /tmp, isolated HOME, blocked network, host paths unavailable.'


def run_sandbox_tests(work, test_file):
    """Execute generated tests only after an actual sandbox check."""
    if not valid_filename(test_file) or not test_file.startswith('test_') or not test_file.endswith('.py'):
        raise ValueError('Unsafe test filename')
    work = Path(work)
    if work.is_symlink() or not work.is_dir() or not regular_file(work / test_file):
        raise ValueError('Unsafe sandbox work or test file')
    for file in work.iterdir():
        if file.is_symlink() or (not file.is_file()) or (file.suffix == '.py' and not regular_file(file)):
            raise ValueError('Unsafe sandbox input entry: ' + str(file))
    ok, message = sandbox_preflight()
    if not ok:
        raise RuntimeError('Sandbox preflight failed; refusing to run generated Python: ' + message)
    start = time.monotonic()
    rc, detail, timed_out = isolated_command(work, ['-I', '-B', '-m', 'unittest', 'discover', '-s', '/work', '-p', test_file, '-v'])
    matches = re.findall(r'Ran (\d+) tests? in ', detail)
    count = int(matches[-1]) if matches else 0
    passed = rc == 0 and count > 0 and re.search(r'(?m)^OK(?:\s|$)', detail) is not None
    status = 'timeout' if timed_out else ('passed' if passed else 'failed')
    return {'status': status, 'test_count': count, 'duration_seconds': round(time.monotonic()-start, 1),
            'summary': (re.findall(r'Ran \d+ tests? in [^\n]+(?:\n+OK[^\n]*)?', detail)[-1] if matches else ''),
            'output_tail': detail[-10000:], 'sandbox': 'bubblewrap-unshare-all',
            'verified_by': 'deterministic unittest subprocess, not LLM'}


def static_audit(folder):
    """Read-only AST audit of outputs, independent from generated tests."""
    report = {}
    for fn in sorted(folder.glob('*.py')):
        if not regular_file(fn):
            raise RuntimeError('Unsafe Python file: ' + str(fn))
        tree = ast.parse(fn.read_text(encoding='utf-8'), filename=fn.name)
        count = sum(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith('test_') for n in ast.walk(tree))
        imports = sorted({n.module or '' for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)} | {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names})
        report[fn.name] = {'test_methods': count, 'imports': imports, 'sha256': digest(fn)}
    return report


def initial_state():
    return {'version': 2, 'tasks': {}, 'model_cooldowns': {}, 'last_run': None}


def select_models(state, stage_index, tried):
    # Stable rotation: vary initial model by stage, but retain all nine fallbacks.
    ordering = MODELS[stage_index % len(MODELS):] + MODELS[:stage_index % len(MODELS)]
    return [m for m in ordering if m not in tried and state['model_cooldowns'].get(m, 0) <= timestamp()]


def assert_committed(folder, expected_signature):
    marker = folder / '.commit.json'
    if folder.is_symlink() or not regular_file(marker):
        raise RuntimeError('Missing/unsafe commit marker: ' + str(folder))
    commit = json.loads(marker.read_text(encoding='utf-8'))
    hashes = commit.get('hashes')
    if commit.get('signature') != expected_signature or not isinstance(hashes, dict) or not hashes:
        raise RuntimeError('Changed task or invalid commit: ' + str(folder))
    if set(x.name for x in folder.iterdir()) != set(hashes) | {'.commit.json'}:
        raise RuntimeError('Output set changed: ' + str(folder))
    for name, value in hashes.items():
        if not valid_filename(name) or not regular_file(folder / name) or digest(folder / name) != value:
            raise RuntimeError('Output integrity failed: ' + str(folder / name))
    return hashes


def valid_review_verdict(verdict):
    """Only accept machine-readable reviewer decisions with typed findings."""
    return (isinstance(verdict, dict) and verdict.get('verdict') in ('pass', 'fail', 'pass_with_findings')
            and isinstance(verdict.get('findings'), list)
            and all(isinstance(f, dict) and isinstance(f.get('severity'), str)
                    and isinstance(f.get('description', f.get('title')), str) for f in verdict['findings']))


def preserve_blocked_review(task_output, stage_id, work, wanted):
    """Preserve full raw review with hash manifest; never masquerade as an approved commit."""
    evidence = task_output / (stage_id + '.blocked-review')
    if evidence.exists() or evidence.is_symlink():
        raise RuntimeError('Blocked review evidence already exists; manual inspection required')
    if not all(valid_filename(n) and regular_file(work / n) for n in wanted):
        raise RuntimeError('Cannot preserve unsafe reviewer output')
    evidence.mkdir(mode=0o700)
    try:
        hashes = {}
        for name in sorted(wanted):
            shutil.copyfile(work / name, evidence / name)
            hashes[name] = digest(evidence / name)
        atomic_json(evidence / '.evidence.json', {'created': stamp(), 'hashes': hashes, 'status': 'blocked_review'})
    except Exception:
        shutil.rmtree(evidence)
        raise
    return evidence


def timer_is_enabled():
    """Treat unknown systemctl state as unsafe, except explicitly disabled/missing."""
    try:
        result = subprocess.run(['systemctl', '--user', 'is-enabled', 'night-pilot.timer'],
                                capture_output=True, text=True, timeout=8)
    except (OSError, subprocess.TimeoutExpired):
        return True
    return result.stdout.strip() not in ('disabled', 'not-found', 'masked')


def inspect_git_remote(repo):
    """Read-only local Git metadata, no fetch/authentication/network or remote URLs."""
    root, git = git_check(repo)
    return {'root': str(root), 'branch': git('branch', '--show-current'),
            'head': git('rev-parse', 'HEAD'),
            'remote_names': git('remote').splitlines(),
            'worktrees': git('worktree', 'list', '--porcelain').count('worktree ')}


def task_signature(folder, spec):
    """Hash workflow schema and all declared inputs (not a signature of identity)."""
    return hashlib.sha256(json.dumps({
        'spec': spec,
        'inputs': {name: digest(folder / name) for name in spec['inputs']},
    }, sort_keys=True).encode()).hexdigest()


def scheduled_approval(root=ROOT, now=None):
    """Fail closed unless exactly one unexpired, hash-pinned V4 task is approved.

    Only a local human can modify the policy file. This guard does NOT establish
    content privacy or prevent exfiltration to explicitly allowed model hosts.
    """
    policy = root / 'schedule-policy.json'
    if policy.is_symlink() or not policy.is_file():
        raise RuntimeError('No approved schedule policy')
    mode = policy.stat().st_mode
    if mode & 0o077 or policy.stat().st_size > 4096:
        raise RuntimeError('Schedule policy must be private (0600) and <=4096 bytes')
    data = json.loads(policy.read_text(encoding='utf-8'))
    if not isinstance(data, dict) or set(data) != {'enabled', 'task_id', 'signature', 'expires_at'}:
        raise RuntimeError('Invalid schedule policy schema')
    if data['enabled'] is not True:
        raise RuntimeError('Scheduling not approved in policy')
    task_id = data['task_id']
    if not isinstance(task_id, str) or not SAFE_ID.fullmatch(task_id):
        raise RuntimeError('Invalid scheduled task ID')
    sig = data['signature']
    if not isinstance(sig, str) or re.fullmatch(r'[0-9a-f]{64}', sig) is None:
        raise RuntimeError('Invalid scheduled signature')
    expiry = data['expires_at']
    if not isinstance(expiry, str) or not expiry.endswith('Z'):
        raise RuntimeError('Schedule expiry must be UTC ISO-8601 Z')
    try:
        deadline = datetime.fromisoformat(expiry.replace('Z', '+00:00'))
    except ValueError as exc:
        raise RuntimeError('Invalid schedule expiry') from exc
    moment = datetime.now(timezone.utc) if now is None else now
    if not moment < deadline <= moment + timedelta(days=7):
        raise RuntimeError('Schedule expired or expiry longer than seven days')
    folder = root / 'inbox' / task_id
    spec = read_workflow(folder)
    if spec['version'] != 4 or len(spec['stages']) > 3:
        raise RuntimeError('Scheduled task must be independently accepted V4, <=3 stages')
    if not any(st.get('validation', {}).get('acceptance_file') for st in spec['stages']):
        raise RuntimeError('No independent acceptance tests in scheduled task')
    if not any(st['role'] == 'reviewer' for st in spec['stages']):
        raise RuntimeError('Scheduled task requires reviewer')
    if task_signature(folder, spec) != sig:
        raise RuntimeError('Scheduled task inputs changed since approval')
    state_path = root / 'factory-state.json'
    if state_path.exists():
        state = json.loads(state_path.read_text(encoding='utf-8'))
        record = state.get('tasks', {}).get(task_id, {})
        if record.get('status') == 'completed' or any(
            v.get('status') in ('blocked_review', 'paused_quota', 'paused_error')
            for v in record.get('stages', {}).values()
        ):
            raise RuntimeError('Task already completed or has a blocked stage')
    claim = root / 'scheduled-claims' / (task_id + '-' + sig + '.json')
    if claim.exists() or claim.is_symlink():
        raise RuntimeError('Schedule approval already consumed')
    return task_id


def claim_scheduled_run(root, task_id, signature):
    """Exactly-once attempt, even after crash. Never retry automatically."""
    claims = root / 'scheduled-claims'
    if claims.is_symlink():
        raise RuntimeError('Unsafe scheduled claim directory')
    claims.mkdir(mode=0o700, parents=True, exist_ok=True)
    if claims.stat().st_mode & 0o077:
        raise RuntimeError('Claim directory permissions too broad')
    path = claims / (task_id + '-' + signature + '.json')
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, 'O_NOFOLLOW'):
        flags |= os.O_NOFOLLOW
    try:
        fd = os.open(path, flags, 0o600)
    except FileExistsError as exc:
        raise RuntimeError('Scheduled approval already consumed; no automatic repeat') from exc
    with os.fdopen(fd, 'w', encoding='utf-8') as stream:
        json.dump({'task_id': task_id, 'signature': signature,
                   'claimed_at': stamp(), 'status': 'claimed_no_auto_retry'}, stream)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())
    return path


def schedule_readiness(root=ROOT):
    """Does not approve jobs or enable timer; verifies template or existing policy."""
    policy = root / 'schedule-policy.json'
    if not policy.exists():
        return {'policy': 'not_created', 'approved': False}
    if policy.is_symlink() or not policy.is_file() or policy.stat().st_mode & 0o077:
        raise RuntimeError('Unsafe schedule policy path or permissions')
    data = json.loads(policy.read_text(encoding='utf-8'))
    if data.get('enabled') is True:
        task = scheduled_approval(root)
        return {'policy': 'approved', 'approved': True, 'task': task}
    if data != {'enabled': False, 'task_id': None, 'signature': None, 'expires_at': None}:
        raise RuntimeError('Invalid inactive schedule policy')
    return {'policy': 'inactive', 'approved': False}


def approve_scheduled_task(task_id, hours=24):
    """Explicit local approval; does not enable/start the systemd timer."""
    if timer_is_enabled():
        raise RuntimeError('Disable timer before editing schedule approval')
    if not isinstance(hours, int) or not 1 <= hours <= 168:
        raise ValueError('Approval duration must be 1..168 hours')
    if not isinstance(task_id, str) or not SAFE_ID.fullmatch(task_id):
        raise ValueError('Invalid task ID')
    if SCHEDULE_POLICY.is_symlink() or (SCHEDULE_POLICY.exists() and
        (SCHEDULE_POLICY.stat().st_mode & 0o077)):
        raise RuntimeError('Unsafe schedule policy')
    if SCHEDULE_POLICY.exists():
        current = json.loads(SCHEDULE_POLICY.read_text(encoding='utf-8'))
        if current.get('enabled') is True:
            raise RuntimeError('Approval already active; revoke it explicitly first')
    folder = INBOX / task_id
    spec = read_workflow(folder)
    signature = task_signature(folder, spec)
    candidate = {'enabled': True, 'task_id': task_id, 'signature': signature,
                 'expires_at': (datetime.now(timezone.utc) + timedelta(hours=hours)).isoformat(timespec='seconds').replace('+00:00','Z')}
    SCHEDULE_POLICY.parent.mkdir(parents=True, exist_ok=True)
    atomic_json(SCHEDULE_POLICY, candidate)
    os.chmod(SCHEDULE_POLICY, 0o600)
    try:
        scheduled_approval()
    except Exception:
        atomic_json(SCHEDULE_POLICY, {'enabled': False, 'task_id': None,
                                      'signature': None, 'expires_at': None})
        raise
    print('Approved exactly one scheduled attempt:', task_id)
    print('Approval expires:', candidate['expires_at'])
    print('Timer NOT enabled; the task can contact approved external model providers.')


def revoke_schedule():
    """Stop new attempts; does not interrupt a currently executing model call."""
    if SCHEDULE_POLICY.is_symlink():
        raise RuntimeError('Unsafe schedule policy symlink')
    atomic_json(SCHEDULE_POLICY, {'enabled': False, 'task_id': None,
                                  'signature': None, 'expires_at': None})
    os.chmod(SCHEDULE_POLICY, 0o600)
    print('Schedule approval revoked. Timer state unchanged; disable it separately if enabled.')


def init_schedule_policy():
    SCHEDULE_POLICY.parent.mkdir(parents=True, exist_ok=True)
    if SCHEDULE_POLICY.exists() or SCHEDULE_POLICY.is_symlink():
        print('Schedule policy already exists; unchanged:', SCHEDULE_POLICY)
        return
    tmp = SCHEDULE_POLICY.with_name('schedule-policy.json.new')
    if tmp.exists() or tmp.is_symlink():
        raise RuntimeError('Unsafe pending schedule-policy file')
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as stream:
        json.dump({'enabled': False, 'task_id': None, 'signature': None,
                   'expires_at': None}, stream, indent=2)
        stream.write('\n')
    os.replace(tmp, SCHEDULE_POLICY)
    print('Created INACTIVE schedule policy:', SCHEDULE_POLICY)


def execute_queue(root=ROOT, adapter=None, only_task=None, scheduled=False):
    inbox = root / 'inbox'
    outputs_root = root / 'factory-results'
    state_path = root / 'factory-state.json'
    if not inbox.is_dir():
        raise RuntimeError('Queue not initialized: ' + str(inbox))
    tasks = []
    for folder in sorted(inbox.iterdir()):
        if folder.is_dir() and not folder.name.startswith('.') and (folder / 'workflow.json').exists():
            tasks.append((folder, read_workflow(folder)))
    if only_task is not None:
        if not SAFE_ID.fullmatch(only_task):
            raise ValueError("Unsafe target task")
        tasks = [(f, spec) for f, spec in tasks if f.name == only_task]
    if scheduled and (only_task is None or len(tasks) != 1):
        raise RuntimeError('Scheduled execution requires exactly one approved task')
    if not tasks:
        print('No matching workflows; legacy tasks preserved.')
        return 0
    lock = root / '.factory.lock'
    if lock.is_symlink():
        raise RuntimeError('Unsafe lock')
    with lock.open('a+') as lockfile:
        try:
            fcntl.flock(lockfile, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print('Another factory execution is active.')
            return 3
        state = json.loads(state_path.read_text(encoding='utf-8')) if state_path.exists() else initial_state()
        if state.get('version') != 2:
            raise RuntimeError('State version mismatch')
        if adapter is None and timer_is_enabled() and not scheduled:
            raise RuntimeError('Unattended timer prohibited: OpenCode model process not OS-sandboxed. Disable night-pilot.timer.')
        binary = binary_path() if adapter is None else None
        if adapter is None:
            agent_sandbox_smoke()
        if adapter is None and any(st.get('validation') for _, spec in tasks for st in spec['stages']):
            ok, msg = sandbox_preflight()
            if not ok:
                raise RuntimeError('Refusing to generate/test code without sandbox: ' + msg)
        outputs_root.mkdir(parents=True, exist_ok=True)
        for folder, spec in tasks:
            taskid = folder.name
            sig = hashlib.sha256(json.dumps({'spec': spec, 'inputs': {n: digest(folder / n) for n in spec['inputs']}}, sort_keys=True).encode()).hexdigest()
            task_state = state['tasks'].setdefault(taskid, {'signature': sig, 'stages': {}})
            if task_state['signature'] != sig:
                raise RuntimeError(taskid + ': inputs/config changed; refusing to overwrite prior results')
            task_output = outputs_root / taskid
            task_output.mkdir(exist_ok=True)
            # Prior outputs are copied into the next stage, preserving handoffs.
            available = {n: folder / n for n in spec['inputs']}
            for i, stage in enumerate(spec['stages']):
                sid = stage['id']
                dest = task_output / sid
                stage_sig = hashlib.sha256((sig + ':' + str(i) + ':' + json.dumps(stage, sort_keys=True)).encode()).hexdigest()
                if dest.exists():
                    hashes = assert_committed(dest, stage_sig)
                    for name in hashes:
                        available[name] = dest / name
                    if task_state['stages'].get(sid, {}).get('status') != 'completed':
                        task_state['stages'][sid] = {'status': 'completed', 'recovered': True, 'finished': stamp()}
                        atomic_json(state_path, state)
                    print(f'[{taskid}/{sid}] already completed: skip', flush=True)
                    continue
                if task_state['stages'].get(sid, {}).get('status') == 'completed':
                    raise RuntimeError('Committed stage missing: ' + taskid + '/' + sid)
                if task_state['stages'].get(sid, {}).get('status') == 'blocked_review':
                    print(f'[{taskid}/{sid}] review previously blocked; no model retries without explicit new task', flush=True)
                    return 2
                print(f'[{taskid}/{sid}] {stage["role"]} starting', flush=True)
                tried = []
                attempts = []
                quota_models = 0
                finished = False
                for attempt in range(1 if scheduled else MAX_ATTEMPTS):
                    remaining = select_models(state, i, tried)
                    if not remaining:
                        break
                    model = remaining[0]
                    tried.append(model)
                    with tempfile.TemporaryDirectory(prefix='factory-stage-') as temp:
                        work = Path(temp)
                        for filename, source in available.items():
                            shutil.copyfile(source, work / filename)
                        (work / 'opencode.json').write_text(json.dumps(RULES, indent=2) + '\n', encoding='utf-8')
                        original = {n: digest(work / n) for n in available}
                        wanted = {o['name'] for o in stage['outputs']}
                        validation_spec = stage.get('validation')
                        input_test_feedback = task_state['stages'].get(sid, {}).get('test_failure_tail', '')
                        prompt = (
                            f'ROLE: {stage["role"]}.\nTASK: {spec["description"]}\n'
                            f'INSTRUCTIONS: {stage["instructions"]}\n'
                            'READ-ONLY INPUTS: ' + ', '.join(sorted(available)) + '\n'
                            'CREATE ONLY: ' + ', '.join(sorted(wanted)) + '\n'
                            'No commands, no external directories, no changes to input files, no other files.\n'
                            'A reviewer must provide independent substantive critique, not merely a completion statement.\n'
                            + ('PREVIOUS TEST FAILURE (FIX THESE DEFECTS):\n' + input_test_feedback[-4000:] if input_test_feedback else '')
                        )
                        status, duration, reason = (adapter(taskid, sid, attempt, model, prompt, work) if adapter else run_model(binary, model, prompt, work))
                        if status == 'success':
                            expected = set(available) | {'opencode.json'} | wanted
                            actual = {p.name for p in work.iterdir()}
                            if actual != expected or any(p.is_symlink() or not p.is_file() for p in work.iterdir()):
                                status, reason = 'invalid', 'missing/unexpected files: ' + repr(sorted(actual ^ expected))
                            elif any(not regular_file(work / n) or digest(work / n) != h for n, h in original.items()):
                                status, reason = 'invalid', 'input modified'
                            elif not regular_file(work / 'opencode.json') or json.loads((work / 'opencode.json').read_text()) != RULES:
                                status, reason = 'invalid', 'permissions changed'
                            else:
                                for out in stage['outputs']:
                                    good, why = verify_output(work / out['name'], out['kind'])
                                    if not good:
                                        status, reason = 'invalid', why
                                        break
                        if status == 'success' and validation_spec:
                            generated = run_sandbox_tests(work, validation_spec['test_file']) if adapter is None else adapter.validate(work, validation_spec['test_file'])
                            acceptance = None
                            if generated['status'] == 'passed' and validation_spec.get('acceptance_file'):
                                acceptance = (run_sandbox_tests(work, validation_spec['acceptance_file']) if adapter is None
                                              else adapter.validate(work, validation_spec['acceptance_file']))
                            report = ({'status': 'passed' if generated['status'] == 'passed' and (acceptance is None or acceptance['status'] == 'passed') else 'failed',
                                       'generated': generated, 'acceptance': acceptance,
                                       'verified_by': 'independent sandbox unittest runs'} if spec['version'] == 4 else generated)
                            if report['status'] != 'passed':
                                bad = acceptance if acceptance is not None and acceptance['status'] != 'passed' else generated
                                status, reason = 'test_failed', ('Tests: ' + bad['status'] + ' ' + bad.get('output_tail', '')[-3500:])
                                task_state['stages'][sid] = {'status': 'retry_pending', 'test_failure_tail': bad.get('output_tail', '')[-4000:]}
                                atomic_json(state_path, state)
                            else:
                                (work / 'validation.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
                                wanted.add('validation.json')
                        if status == 'success' and spec['version'] == 4 and stage['role'] == 'reviewer':
                            verdict_file = work / 'verdict.json'
                            verdict = json.loads(verdict_file.read_text(encoding='utf-8')) if regular_file(verdict_file) else {}
                            if not valid_review_verdict(verdict):
                                status, reason = 'invalid', 'review verdict schema invalid; requires verdict and list of findings'
                            elif verdict.get('verdict') != 'pass' or verdict['findings']:
                                evidence_dir = preserve_blocked_review(task_output, sid, work, wanted)
                                task_state['stages'][sid] = {'status': 'blocked_review',
                                    'reason': 'V4 strict review gate: verdict=pass and findings=[] required',
                                    'review_verdict': verdict.get('verdict'),
                                    'review_findings': verdict['findings'],
                                    'review_evidence': str(evidence_dir), 'model': model, 'finished': stamp()}
                                atomic_json(state_path, state)
                                print(f'[{taskid}/{sid}] BLOCKED: review evidence saved to {evidence_dir}', flush=True)
                                return 2
                        attempts.append({'model': model, 'status': status, 'seconds': duration, 'reason': str(reason)[:240]})
                        print(f'  {model.split("/")[-1]}: {status} {duration}s {str(reason)[:110]}', flush=True)
                        if status == 'success':
                            pending = task_output / (sid + '.pending')
                            if pending.exists():
                                raise RuntimeError('Pending output exists; inspect: ' + str(pending))
                            pending.mkdir()
                            for name in wanted:
                                shutil.copyfile(work / name, pending / name)
                            hashes = {name: digest(pending / name) for name in wanted}
                            atomic_json(pending / '.commit.json', {'signature': stage_sig, 'hashes': hashes})
                            os.rename(pending, dest)
                            for name in hashes:
                                available[name] = dest / name
                            task_state['stages'][sid] = {'status': 'completed', 'model': model, 'attempts': attempts, 'finished': stamp()}
                            atomic_json(state_path, state)
                            finished = True
                            break
                        # After a quota, permit only one alternative model probe.
                        # A failed alternative means shared limits cannot be ruled out.
                        if quota_models >= 1 and status != 'success':
                            if status in ('quota', 'shared_quota'):
                                state['model_cooldowns'][model] = timestamp() + COOLDOWN_SECONDS
                            task_state['stages'][sid] = {'status': 'paused_quota', 'attempts': attempts}
                            state['last_run'] = stamp()
                            atomic_json(state_path, state)
                            print('Alternative model did not succeed; stopping after quota.', flush=True)
                            return 2
                        if status in ('quota', 'shared_quota'):
                            state['model_cooldowns'][model] = timestamp() + COOLDOWN_SECONDS
                            quota_models += 1
                            # One different-model probe, but never retry in the face of shared signals.
                            if status == 'shared_quota' or quota_models >= 2:
                                task_state['stages'][sid] = {'status': 'paused_quota', 'attempts': attempts}
                                state['last_run'] = stamp()
                                atomic_json(state_path, state)
                                print('Quota may be shared; stopping rather than cycling accounts/models.', flush=True)
                                return 2
                        if status == 'region':
                            state['model_cooldowns'][model] = timestamp() + 30 * 86400
                        if status == 'other':
                            task_state['stages'][sid] = {'status': 'paused_error', 'attempts': attempts}
                            atomic_json(state_path, state)
                            return 2
                if not finished:
                    task_state['stages'][sid] = {'status': 'retry_pending', 'attempts': attempts}
                    atomic_json(state_path, state)
                    return 2
            task_state['status'] = 'completed'
            task_state['finished'] = stamp()
            atomic_json(state_path, state)
        state['last_run'] = stamp()
        atomic_json(state_path, state)
        return 0


def init_factory():
    folder = INBOX / '03-software-factory'
    INBOX.mkdir(parents=True, exist_ok=True)
    if folder.exists():
        print('Already exists; no changes:', folder)
        return
    folder.mkdir()
    (folder / 'brief.txt').write_text(
        'Build an ORIGINAL small Python library for normalizing incident records. '
        'Inputs are a list of dictionaries with id, status, severity. Trim whitespace, '
        'uppercase status and severity, and keep the last occurrence of each id while '
        'preserving the first-seen order. Add draft unit tests. Do not use dependencies.\n', encoding='utf-8')
    atomic_json(folder / 'workflow.json', {
        'version': 2,
        'description': 'Software Factory pilot: Python incident normalization library (draft only)',
        'inputs': ['brief.txt'],
        'stages': [
            {'id': '01-plan', 'role': 'planner',
             'instructions': 'Read brief.txt. Write plan.md with # Plan, acceptance criteria, edge cases, and interface. No implementation yet.',
             'outputs': [{'name': 'plan.md', 'kind': 'markdown'}]},
            {'id': '02-build', 'role': 'developer',
             'instructions': 'Read brief.txt and plan.md. Produce incident_normalizer.py implementing normalization. Produce test_normalizer.py with unittest tests. Do not run them. Do not write other files.',
             'outputs': [{'name': 'incident_normalizer.py', 'kind': 'python'}, {'name': 'test_normalizer.py', 'kind': 'python'}]},
            {'id': '03-review', 'role': 'reviewer',
             'instructions': 'Independently review implementation versus brief and plan. Do not execute code or alter source. Write review.md including # Review, defects, test gaps, risks and verdict. Write verdict.json with keys verdict and findings (list). Do not claim tests passed.',
             'outputs': [{'name': 'review.md', 'kind': 'markdown'}, {'name': 'verdict.json', 'kind': 'json'}]},
        ],
    })
    print('Created software factory sample:', folder)
    print('WARNING: code is NOT executed or semantically validated. Human review required.')


def init_verified_factory():
    folder = INBOX / '04-software-factory-verified'
    INBOX.mkdir(parents=True, exist_ok=True)
    if folder.exists():
        print('Already exists; unchanged:', folder)
        return
    folder.mkdir()
    (folder / 'brief.txt').write_text(
        'Develop a stdlib-only incident normalization library. Each input record has id, status, severity. '
        'Trim strings, uppercase status/severity strings; deduplicate by normalized id preserving first-seen order '
        'but taking last values. Do not mutate input. Include meaningful unittest tests for missing fields, '
        'duplicate precedence, immutability, Unicode whitespace and error cases. No external dependencies.\n', encoding='utf-8')
    atomic_json(folder / 'workflow.json', {
        'version': 3, 'description': 'Software Factory V3: independently tested incident normalization',
        'inputs': ['brief.txt'], 'stages': [
            {'id': '01-plan', 'role': 'planner',
             'instructions': 'Read brief. Write plan.md with # Plan, API, acceptance criteria and edge cases.',
             'outputs': [{'name': 'plan.md', 'kind': 'markdown'}]},
            {'id': '02-build', 'role': 'developer',
             'instructions': 'Implement incident_normalizer.py and test_normalizer.py using stdlib unittest. '
                             'They will be run automatically by an isolated validator, and you may receive their failures. '
                             'Ensure tests import the module and test intended behavior. Do not create validation.json yourself.',
             'outputs': [{'name': 'incident_normalizer.py', 'kind': 'python'},
                         {'name': 'test_normalizer.py', 'kind': 'python'}],
             'validation': {'runner': 'unittest', 'test_file': 'test_normalizer.py'}},
            {'id': '03-review', 'role': 'reviewer',
             'instructions': 'Review implementation against brief and plan. Inspect validation.json carefully; '
                             'do not claim tests passed without its evidence. Write # Review in review.md, '
                             'and verdict.json with verdict and findings. Identify test gaps even when tests passed.',
             'outputs': [{'name': 'review.md', 'kind': 'markdown'}, {'name': 'verdict.json', 'kind': 'json'}]},
        ]})
    print('Created validated software factory:', folder)



def init_v4_factory():
    """Create standalone demo with trusted acceptance test provided BEFORE development."""
    folder = INBOX / '05-software-factory-acceptance'
    if folder.exists():
        print('Already exists; unchanged:', folder)
        return
    INBOX.mkdir(parents=True, exist_ok=True)
    folder.mkdir()
    (folder / 'brief.txt').write_text(
        'Implement incident_normalization.py exporting normalize_incidents(records). '
        'Accept list of dictionaries with string id/status/severity. Trim each string, '
        'uppercase status and severity. Deduplicate by trimmed case-sensitive id, '
        'keeping the first-seen position and latest values. Never mutate inputs. '
        'Raise TypeError or ValueError for invalid records. Stdlib only.\n', encoding='utf-8')
    (folder / 'test_acceptance.py').write_text("""import unittest
from incident_normalization import normalize_incidents

class Contract(unittest.TestCase):
    def test_public_import_and_order(self):
        result = normalize_incidents([
            {'id':' a ', 'status':'open', 'severity':' low '},
            {'id':'b','status':'hold','severity':'medium'},
            {'id':'a','status':'closed','severity':'high'}])
        self.assertEqual(result, [
            {'id':'a','status':'CLOSED','severity':'HIGH'},
            {'id':'b','status':'HOLD','severity':'MEDIUM'}])
    def test_no_mutation(self):
        items = [{'id':' a ', 'status':'open', 'severity':'low'}]
        result = normalize_incidents(items)
        self.assertEqual(items[0]['id'], ' a ')
        self.assertIsNot(items[0], result[0])
    def test_invalid_data(self):
        with self.assertRaises((TypeError, ValueError)):
            normalize_incidents([{'id':1,'status':'open','severity':'low'}])
""", encoding='utf-8')
    atomic_json(folder / 'workflow.json', {'version': 4, 'description': 'V4 original incident normalizer with independent contract',
        'inputs': ['brief.txt', 'test_acceptance.py'], 'stages': [
            {'id':'01-plan','role':'planner', 'instructions':'Read brief and acceptance tests, write a plan matching the required import contract.',
             'outputs':[{'name':'plan.md','kind':'markdown'}]},
            {'id':'02-build','role':'developer', 'instructions':'Create incident_normalization.py and test_generated.py. Follow the acceptance tests exactly. Do not change acceptance tests.',
             'outputs':[{'name':'incident_normalization.py','kind':'python'}, {'name':'test_generated.py','kind':'python'}],
             'validation':{'runner':'unittest', 'test_file':'test_generated.py', 'acceptance_file':'test_acceptance.py'}},
            {'id':'03-review','role':'reviewer', 'instructions':'Examine implementation, plan, generated tests and both sets of validation evidence. Return pass only with zero findings; otherwise fail and report defects.',
             'outputs':[{'name':'review.md','kind':'markdown'}, {'name':'verdict.json','kind':'json'}]}
        ]})
    print('Created V4 independent acceptance workflow:', folder)


def init_v6_factory():
    """Create standalone demo with trusted acceptance test provided BEFORE development."""
    folder = INBOX / '06-confinement-integration'
    if folder.exists():
        print('Already exists; unchanged:', folder)
        return
    INBOX.mkdir(parents=True, exist_ok=True)
    folder.mkdir()
    (folder / 'brief.txt').write_text(
        'Implement incident_normalization.py exporting normalize_incidents(records). '
        'Accept list of dictionaries with string id/status/severity. Trim each string, '
        'uppercase status and severity. Deduplicate by trimmed case-sensitive id, '
        'keeping the first-seen position and latest values. Never mutate inputs. '
        'Raise TypeError or ValueError for invalid records. Stdlib only.\n', encoding='utf-8')
    (folder / 'test_acceptance.py').write_text("""import unittest
from incident_normalization import normalize_incidents

class Contract(unittest.TestCase):
    def test_public_import_and_order(self):
        result = normalize_incidents([
            {'id':' a ', 'status':'open', 'severity':' low '},
            {'id':'b','status':'hold','severity':'medium'},
            {'id':'a','status':'closed','severity':'high'}])
        self.assertEqual(result, [
            {'id':'a','status':'CLOSED','severity':'HIGH'},
            {'id':'b','status':'HOLD','severity':'MEDIUM'}])
    def test_no_mutation(self):
        items = [{'id':' a ', 'status':'open', 'severity':'low'}]
        result = normalize_incidents(items)
        self.assertEqual(items[0]['id'], ' a ')
        self.assertIsNot(items[0], result[0])
    def test_invalid_data(self):
        with self.assertRaises((TypeError, ValueError)):
            normalize_incidents([{'id':1,'status':'open','severity':'low'}])
""", encoding='utf-8')
    atomic_json(folder / 'workflow.json', {'version': 4, 'description': 'V4 original incident normalizer with independent contract',
        'inputs': ['brief.txt', 'test_acceptance.py'], 'stages': [
            {'id':'01-plan','role':'planner', 'instructions':'Read brief and acceptance tests, write a plan matching the required import contract.',
             'outputs':[{'name':'plan.md','kind':'markdown'}]},
            {'id':'02-build','role':'developer', 'instructions':'Create incident_normalization.py and test_generated.py. Follow the acceptance tests exactly. Do not change acceptance tests.',
             'outputs':[{'name':'incident_normalization.py','kind':'python'}, {'name':'test_generated.py','kind':'python'}],
             'validation':{'runner':'unittest', 'test_file':'test_generated.py', 'acceptance_file':'test_acceptance.py'}},
            {'id':'03-review','role':'reviewer', 'instructions':'Examine implementation, plan, generated tests and both sets of validation evidence. Return pass only with zero findings; otherwise fail and report defects.',
             'outputs':[{'name':'review.md','kind':'markdown'}, {'name':'verdict.json','kind':'json'}]}
        ]})
    print('Created V6 sandboxed integration workflow:', folder)



def init_v7_factory():
    """Create standalone demo with trusted acceptance test provided BEFORE development."""
    folder = INBOX / '07-egress-policy-integration'
    if folder.exists():
        print('Already exists; unchanged:', folder)
        return
    INBOX.mkdir(parents=True, exist_ok=True)
    folder.mkdir()
    (folder / 'brief.txt').write_text(
        'Implement incident_normalization.py exporting normalize_incidents(records). '
        'Accept list of dictionaries with string id/status/severity. Trim each string, '
        'uppercase status and severity. Deduplicate by trimmed case-sensitive id, '
        'keeping the first-seen position and latest values. Never mutate inputs. '
        'Raise TypeError or ValueError for invalid records. Stdlib only.\n', encoding='utf-8')
    (folder / 'test_acceptance.py').write_text("""import unittest
from incident_normalization import normalize_incidents

class Contract(unittest.TestCase):
    def test_public_import_and_order(self):
        result = normalize_incidents([
            {'id':' a ', 'status':'open', 'severity':' low '},
            {'id':'b','status':'hold','severity':'medium'},
            {'id':'a','status':'closed','severity':'high'}])
        self.assertEqual(result, [
            {'id':'a','status':'CLOSED','severity':'HIGH'},
            {'id':'b','status':'HOLD','severity':'MEDIUM'}])
    def test_no_mutation(self):
        items = [{'id':' a ', 'status':'open', 'severity':'low'}]
        result = normalize_incidents(items)
        self.assertEqual(items[0]['id'], ' a ')
        self.assertIsNot(items[0], result[0])
    def test_invalid_data(self):
        with self.assertRaises((TypeError, ValueError)):
            normalize_incidents([{'id':1,'status':'open','severity':'low'}])
""", encoding='utf-8')
    atomic_json(folder / 'workflow.json', {'version': 4, 'description': 'V4 original incident normalizer with independent contract',
        'inputs': ['brief.txt', 'test_acceptance.py'], 'stages': [
            {'id':'01-plan','role':'planner', 'instructions':'Read brief and acceptance tests, write a plan matching the required import contract.',
             'outputs':[{'name':'plan.md','kind':'markdown'}]},
            {'id':'02-build','role':'developer', 'instructions':'Create incident_normalization.py and test_generated.py. Follow the acceptance tests exactly. Do not change acceptance tests.',
             'outputs':[{'name':'incident_normalization.py','kind':'python'}, {'name':'test_generated.py','kind':'python'}],
             'validation':{'runner':'unittest', 'test_file':'test_generated.py', 'acceptance_file':'test_acceptance.py'}},
            {'id':'03-review','role':'reviewer', 'instructions':'Examine implementation, plan, generated tests and both sets of validation evidence. Return pass only with zero findings; otherwise fail and report defects.',
             'outputs':[{'name':'review.md','kind':'markdown'}, {'name':'verdict.json','kind':'json'}]}
        ]})
    print('Created V7 egress-isolated integration workflow:', folder)



def signature_for_task(task, spec):
    return hashlib.sha256(json.dumps({'spec':spec,'inputs':{n:digest(task/n) for n in spec['inputs']}},sort_keys=True).encode()).hexdigest()

def git_check(repo):
    """Ground repo and dirty state before modifying anything."""
    repo = Path(repo).expanduser()
    if repo.is_symlink() or not repo.is_dir():
        raise ValueError('Repo missing or symlink')
    repo = repo.resolve(strict=True)
    def git(*args):
        return subprocess.run(['git','-C',str(repo),*args],capture_output=True,text=True,timeout=20,check=True).stdout.strip()
    if git('rev-parse','--show-toplevel') != str(repo):
        raise ValueError('Must provide top-level Git directory, not subdirectory')
    if git('rev-parse','--is-bare-repository') != 'false':
        raise ValueError('Bare repositories not supported')
    if git('status','--porcelain'):
        raise RuntimeError('Repository contains uncommitted or untracked files')
    return repo, git


def prepare_worktree(repo_path, taskid):
    """Explicit export only. No commit, merge, push, or writes to main checkout."""
    if not SAFE_ID.fullmatch(taskid):
        raise ValueError('Unsafe task ID')
    repo, git = git_check(repo_path)
    output = RESULTS / taskid
    if not output.is_dir() or output.is_symlink():
        raise ValueError('No verified result folder')
    task = INBOX / taskid
    spec = read_workflow(task)
    if spec['version'] != 4:
        raise ValueError('Only V4 independently accepted tasks may be exported')
    state = json.loads(STATE.read_text())
    if state['tasks'].get(taskid,{}).get('status') != 'completed':
        raise ValueError('Task not completed')
    reviewer = next((s for s in spec['stages'] if s['role']=='reviewer'),None)
    if reviewer is None:
        raise ValueError('Missing independent reviewer')
    rev = output / reviewer['id'] / 'verdict.json'
    if not regular_file(rev):
        raise ValueError('Missing reviewer verdict')
    rev_idx = spec['stages'].index(reviewer)
    rev_sig = hashlib.sha256((signature_for_task(task, spec) + ':' + str(rev_idx) + ':' + json.dumps(reviewer,sort_keys=True)).encode()).hexdigest()
    assert_committed(output / reviewer['id'], rev_sig)
    verdict = json.loads(rev.read_text())
    if verdict.get('verdict') != 'pass' or verdict.get('findings') != []:
        raise ValueError('Review not approved without findings')
    developers = [s for s in spec['stages'] if s['role']=='developer']
    if len(developers) != 1:
        raise ValueError('Expected exactly one developer')
    stage = developers[0]
    build = output / stage['id']
    report = json.loads((build / 'validation.json').read_text())
    if report.get('status') != 'passed' or not report.get('acceptance') or report['acceptance'].get('status') != 'passed':
        raise ValueError('Independent acceptance not passed')
    signature = signature_for_task(task, spec)
    idx = spec['stages'].index(stage)
    stage_sig = hashlib.sha256((signature + ':' + str(idx) + ':' + json.dumps(stage,sort_keys=True)).encode()).hexdigest()
    assert_committed(build, stage_sig)
    branch = 'night-factory/' + taskid
    worktree = BASE / 'git-worktrees' / taskid
    if worktree.exists() or worktree.is_symlink():
        raise RuntimeError('Destination already exists; refusing overwrite')
    if git('branch','--list',branch):
        raise RuntimeError('Branch already exists; refusing overwrite')
    if git('ls-tree','HEAD','night-factory-output'):
        raise RuntimeError('Repository already tracks night-factory-output; refusing collision')
    worktree.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(['git','-C',str(repo),'worktree','add','-b',branch,str(worktree),'HEAD'],check=True,timeout=45)
    staging_parent = worktree / 'night-factory-output'
    if staging_parent.is_symlink() or staging_parent.exists():
        raise RuntimeError('Worktree already contains output location; manual inspection required')
    dest = staging_parent / taskid
    dest.mkdir(parents=True)
    for item in stage['outputs']:
        src=build/item['name']
        if item['kind'] == 'python':
            shutil.copyfile(src, dest / src.name)
    print('Staged generated Python files for human review:', dest)
    print('Branch:', branch)
    print('No commit, merge, push or main-checkout modification performed.')

def install():
    binary = binary_path()
    for dest in (SCRIPT, SERVICE, TIMER):
        if dest.is_symlink():
            raise RuntimeError('Refusing symlink destination: ' + str(dest))
    if SCRIPT.exists() and not ('OpenCode night queue v1' in SCRIPT.read_text() or ('Night Factory v2' in SCRIPT.read_text() or 'Night Factory v3' in SCRIPT.read_text() or 'Night Factory v4' in SCRIPT.read_text() or 'Night Factory v5' in SCRIPT.read_text() or 'Night Factory v6' in SCRIPT.read_text() or 'Night Factory v7' in SCRIPT.read_text() or 'Night Factory v8' in SCRIPT.read_text())):
        raise RuntimeError('Unexpected installed script; refusing replacement')
    if SERVICE.exists() and not ('OpenCode night' in SERVICE.read_text() or 'Night Factory' in SERVICE.read_text()):
        raise RuntimeError('Unknown service; refusing replacement')
    if TIMER.exists() and not ('OpenCode night' in TIMER.read_text() or 'Night Factory' in TIMER.read_text()):
        raise RuntimeError('Unknown timer; refusing replacement')
    SCRIPT.parent.mkdir(parents=True, exist_ok=True)
    UNIT_DIR.mkdir(parents=True, exist_ok=True)
    # Check no running predecessor before overwriting.
    active = subprocess.run(['systemctl', '--user', 'is-active', '--quiet', 'night-pilot.service'])
    if active.returncode == 0:
        raise RuntimeError('night-pilot.service is active; do not replace an active runner')
    if timer_is_enabled():
        raise RuntimeError('Refusing installation while night-pilot.timer is enabled or unknown')
    # Snapshot installed V7 independently; refuse to replace an existing backup.
    for source, backup in ((SCRIPT, SCRIPT.with_name('night_runner.v7.backup.py')),
                           (SERVICE, SERVICE.with_suffix('.service.v7.backup')),
                           (TIMER, TIMER.with_suffix('.timer.v7.backup'))):
        if backup.is_symlink(): raise RuntimeError('Unsafe V7 backup')
        if source.exists() and not backup.exists():
            shutil.copy2(source, backup)
            backup.chmod(0o600)
    # Keep full installed V6 and units for deterministic rollback, never overwrite.
    for source,backup in ((SCRIPT,SCRIPT.with_name('night_runner.v6.backup.py')),
                          (SERVICE,SERVICE.with_suffix('.service.v6.backup')),
                          (TIMER,TIMER.with_suffix('.timer.v6.backup'))):
        if backup.is_symlink(): raise RuntimeError('Unsafe V6 backup')
        if source.exists() and not backup.exists():
            shutil.copy2(source,backup)
            backup.chmod(0o600)
    # Preserve currently installed V5 and service independently; never overwrite backups.
    for source, backup in ((SCRIPT, SCRIPT.with_name('night_runner.v5.backup.py')),
                           (SERVICE, SERVICE.with_suffix('.service.v5.backup')),
                           (TIMER, TIMER.with_suffix('.timer.v5.backup'))):
        if backup.is_symlink():
            raise RuntimeError('Unsafe V5 backup destination')
        if source.exists() and not backup.exists():
            shutil.copy2(source, backup)
            backup.chmod(0o600)
    # Preserve installed V4 atomically as rollback candidate; never overwrite an older backup.
    for source, backup in ((SCRIPT, SCRIPT.with_name('night_runner.v4.backup.py')),
                           (SERVICE, SERVICE.with_suffix('.service.v4.backup')),
                           (TIMER, TIMER.with_suffix('.timer.v4.backup'))):
        if source.exists() and not backup.exists():
            if backup.is_symlink(): raise RuntimeError('Unsafe V4 backup')
            shutil.copy2(source, backup)
            backup.chmod(0o600)
    # Preserve current V3 independently before V4 replacement.
    for source, backup in ((SCRIPT, SCRIPT.with_name('night_runner.v3.backup.py')),
                           (SERVICE, SERVICE.with_suffix('.service.v3.backup')),
                           (TIMER, TIMER.with_suffix('.timer.v3.backup'))):
        if source.exists() and not backup.exists():
            if backup.is_symlink(): raise RuntimeError('Unsafe V3 backup destination')
            shutil.copy2(source, backup)
            backup.chmod(0o600)
    # Preserve known-good V2 and unit files before first V3 replacement.
    # Refuse to overwrite existing backups, so rollback remains deterministic.
    for source, backup in ((SCRIPT, SCRIPT.with_name('night_runner.v2.backup.py')),
                           (SERVICE, SERVICE.with_suffix('.service.v2.backup')),
                           (TIMER, TIMER.with_suffix('.timer.v2.backup'))):
        if source.exists() and not backup.exists():
            if backup.is_symlink():
                raise RuntimeError('Unsafe backup destination: ' + str(backup))
            shutil.copy2(source, backup)
            backup.chmod(0o600)
    if Path(__file__).resolve() != SCRIPT.resolve():
        temp = SCRIPT.with_name(SCRIPT.name + '.new')
        shutil.copyfile(__file__, temp)
        temp.chmod(0o600)
        os.replace(temp, SCRIPT)
    private_users = 'yes'  # Compatible in full matrix without RestrictSUIDSGID; do not downgrade
    service = ('[Unit]\nDescription=Night Factory v8.6 - constrained scheduled executor\n'
               '[Service]\nType=oneshot\nTimeoutStartSec=1200\n'
               f'Environment="OPENCODE_BIN={binary}"\n'
               f'ExecStart=/usr/bin/python3 {SCRIPT} --scheduled\n'
               f'NoNewPrivileges=yes\nPrivateUsers={private_users}\nPrivateTmp=yes\nProtectSystem=strict\n'
               'ProtectHome=read-only\n'
               f'ReadWritePaths={ROOT}\n'
               'ProtectKernelTunables=no\nProtectKernelModules=yes\n'
               'ProtectControlGroups=yes\nRestrictSUIDSGID=no\n'
               'LockPersonality=yes\nRestrictRealtime=yes\n'
               'SystemCallArchitectures=native\n'
               'UMask=0077\nLimitCORE=0\nMemoryMax=2G\nMemorySwapMax=0\n'
               'TasksMax=128\nTimeoutStopSec=15\n')
    timer = ('[Unit]\nDescription=Night Factory v8 daily 02:00 (explicit opt-in only)\n'
             '[Timer]\nOnCalendar=*-*-* 02:00:00\nPersistent=false\n'
             'RandomizedDelaySec=10m\nAccuracySec=1m\n'
             'Unit=night-pilot.service\n'
             '[Install]\nWantedBy=timers.target\n')
    for dest, content in ((SERVICE, service), (TIMER, timer)):
        temp = dest.with_name(dest.name + '.new')
        temp.write_text(content, encoding='utf-8')
        os.replace(temp, dest)
    print('Installed one runner:', SCRIPT)
    print('PrivateUsers compatibility mode:', private_users)
    print('Updated systemd unit and timer; did not start or enable either.')
    print('Run: systemctl --user daemon-reload')


def self_test():
    # All tests run with fake adapters, never OpenCode API.
    with tempfile.TemporaryDirectory(prefix='factory-v2-test-') as td:
        root = Path(td)
        task = root / 'inbox' / '01-check'
        task.mkdir(parents=True)
        (task / 'brief.txt').write_text('A complete sample task\n')
        atomic_json(task / 'workflow.json', {
            'version': 2, 'description': 'test', 'inputs': ['brief.txt'],
            'stages': [
                {'id': '01-plan', 'role': 'planner', 'instructions': 'Create a useful plan with one documented requirement.', 'outputs': [{'name': 'plan.md', 'kind': 'markdown'}]},
                {'id': '02-build', 'role': 'developer', 'instructions': 'Create a simple python function and avoid side effects.', 'outputs': [{'name': 'code.py', 'kind': 'python'}]},
            ]})
        calls = []
        def adapter(taskid, sid, attempt, model, prompt, work):
            calls.append((sid, model))
            if sid == '01-plan' and attempt == 0:
                return 'quota', 0, 'simulated model rate limit'
            if sid == '01-plan' and attempt == 1:
                (work / 'plan.md').write_text('# Plan\nImplement function.\n')
                return 'success', 0, ''
            if sid == '02-build':
                assert (work / 'plan.md').exists(), 'Missing handoff from planner'
                (work / 'code.py').write_text('def answer():\n    return 42\n')
                return 'success', 0, ''
            raise AssertionError('Unexpected call')
        assert execute_queue(root, adapter) == 0
        assert len(calls) == 3
        assert calls[0][1] != calls[1][1]
        assert execute_queue(root, adapter) == 0 and len(calls) == 3
        assert (root / 'factory-results/01-check/02-build/code.py').exists()
        # Simulate crash after committed output before saving status.
        s = json.loads((root / 'factory-state.json').read_text())
        del s['tasks']['01-check']['stages']['02-build']
        atomic_json(root / 'factory-state.json', s)
        assert execute_queue(root, adapter) == 0 and len(calls) == 3
        recovered = json.loads((root / 'factory-state.json').read_text())
        assert recovered['tasks']['01-check']['stages']['02-build']['recovered']
        # Integrity tampering must be detected before accepting completed work.
        committed_file = root / 'factory-results/01-check/02-build/code.py'
        original_bytes = committed_file.read_bytes()
        committed_file.write_text('changed')
        try:
            execute_queue(root, adapter)
        except RuntimeError as exc:
            assert 'integrity' in str(exc).lower()
        else:
            raise AssertionError('Expected integrity failure')
        committed_file.write_bytes(original_bytes)
        # Confirm shared quota refuses a second probe.
        bad = root / 'inbox/02-quota'
        bad.mkdir()
        (bad / 'brief.txt').write_text('test sample')
        atomic_json(bad / 'workflow.json', {
            'version': 2, 'description': 'quota test', 'inputs': ['brief.txt'],
            'stages': [{'id': '01-plan', 'role': 'planner', 'instructions': 'Generate a plan that is at least twenty chars.',
                        'outputs': [{'name': 'plan.md', 'kind': 'markdown'}]}]})
        tries = []
        def quota_adapter(taskid, sid, attempt, model, prompt, work):
            tries.append(model)
            return 'quota', 0, 'simulated 429'
        assert execute_queue(root, quota_adapter) == 2
        assert len(tries) == 2
    validation_self_test()
    print('SELF-TEST OK: quotas, failover, recovery, tamper detection, test failure retry, validated reviewer handoff. No model calls.')


def validation_self_test():
    with tempfile.TemporaryDirectory(prefix='factory-v3-test-') as td:
        root = Path(td)
        task = root / 'inbox/01-tests'
        task.mkdir(parents=True)
        (task / 'brief.txt').write_text('Create small code and tests')
        atomic_json(task / 'workflow.json', {'version': 3, 'description': 'test', 'inputs': ['brief.txt'], 'stages': [
            {'id': '01-build', 'role': 'developer', 'instructions': 'Write Python implementation with unittest suite.',
             'outputs': [{'name': 'code.py', 'kind': 'python'}, {'name': 'test_code.py', 'kind': 'python'}],
             'validation': {'runner': 'unittest', 'test_file': 'test_code.py'}},
            {'id': '02-review', 'role': 'reviewer', 'instructions': 'Review code and verified test results.',
             'outputs': [{'name': 'review.md', 'kind': 'markdown'}]}]})
        class Fake:
            calls = 0
            checks = 0
            def __call__(self, taskid, sid, attempt, model, prompt, work):
                self.calls += 1
                if sid == '01-build':
                    if attempt: assert 'PREVIOUS TEST FAILURE' in prompt
                    (work/'code.py').write_text('def f(): return 1\n')
                    (work/'test_code.py').write_text('import unittest\nclass T(unittest.TestCase):\n def test_f(self): pass\n')
                else:
                    assert (work/'validation.json').exists()
                    assert json.loads((work/'validation.json').read_text())['status']=='passed'
                    (work/'review.md').write_text('# Review\nResults confirmed.\n')
                return 'success', 0, ''
            def validate(self, work, test_file):
                self.checks += 1
                return {'status': 'failed' if self.checks == 1 else 'passed', 'test_count': 1, 'output_tail': 'simulated assertion failed' if self.checks == 1 else 'Ran 1 test in 0.00s\nOK', 'sandbox': 'simulated'}
        adapter=Fake()
        assert execute_queue(root, adapter)==0 and adapter.calls==3 and adapter.checks==2
        assert execute_queue(root, adapter)==0 and adapter.calls==3
        target=root/'factory-results/01-tests/01-build/validation.json'
        assert json.loads(target.read_text())['status']=='passed'
        assert not (root/'factory-results/01-tests/01-build/test_code.py').is_symlink()
        # validation rejects badly configured tasks early
        spec=json.loads((task/'workflow.json').read_text())
        spec['stages'][0]['validation']['test_file']='../oops.py'
        atomic_json(task/'workflow.json',spec)
        try: read_workflow(task)
        except ValueError: pass
        else: raise AssertionError('Unsafe test path accepted')


def status():
    if not STATE.exists():
        print('No v2 state yet. Legacy v1 results are untouched.')
        return
    state = json.loads(STATE.read_text())
    for taskid, data in sorted(state.get('tasks', {}).items()):
        print(taskid + ': ' + data.get('status', 'in progress'))
        for sid, s in sorted(data.get('stages', {}).items()):
            last = s.get('attempts', [])[-1] if s.get('attempts') else None
            print('  ', sid, s['status'], last['model'].split('/')[-1] if last else '')
    blocked = {k.split('/')[-1]: int(v-timestamp()) for k, v in state.get('model_cooldowns', {}).items() if v > timestamp()}
    if blocked:
        print('Model cooldowns (seconds remaining):', blocked)
    print('Results:', RESULTS)


def main():
    parser = argparse.ArgumentParser(description='Night Factory v8: manual runs plus hash-pinned scheduled policy')
    group = parser.add_mutually_exclusive_group(required=True)
    for name in ('self-test', 'preflight', 'sandbox-check', 'audit-existing', 'init-factory', 'init-verified-factory', 'init-v4-factory', 'init-v6-factory', 'init-v7-factory', 'agent-smoke', 'service-smoke', 'scheduled', 'schedule-check', 'init-schedule-policy', 'approve-schedule', 'revoke-schedule', 'run-task', 'prepare-worktree', 'inspect-repo', 'install', 'run', 'status'):
        group.add_argument('--' + name, action='store_true')
    parser.add_argument('--repo', help='Top-level trusted Git repository for explicit worktree export')
    parser.add_argument('--expires-hours', type=int, default=24, help='Explicit schedule approval lifetime (1..168 hours)')
    parser.add_argument('--task', help='Completed V4 task ID for explicit worktree export')
    args = parser.parse_args()
    if args.self_test:
        self_test()
    elif args.preflight:
        print('OpenCode:', binary_path())
        print('Preflight OK: no remote model calls, no changes')
    elif args.init_factory:
        init_factory()
    elif args.init_verified_factory:
        init_verified_factory()
    elif args.sandbox_check:
        ok, msg = sandbox_preflight()
        print(('SANDBOX READY: ' if ok else 'SANDBOX UNAVAILABLE: ') + msg)
        if not ok: sys.exit(2)
    elif args.audit_existing:
        path = RESULTS / '03-software-factory/02-build'
        if not path.is_dir(): raise RuntimeError('No existing V2 build found')
        print(json.dumps(static_audit(path), indent=2))
        report = run_sandbox_tests(path, 'test_normalizer.py')
        print(json.dumps(report, indent=2))
        if report['status'] != 'passed': sys.exit(2)
    elif args.init_v4_factory:
        init_v4_factory()
    elif args.init_v6_factory:
        init_v6_factory()
    elif args.init_v7_factory:
        init_v7_factory()
    elif args.agent_smoke:
        print(agent_sandbox_smoke())
    elif args.approve_schedule:
        if not args.task: parser.error('--approve-schedule requires --task')
        approve_scheduled_task(args.task, args.expires_hours)
    elif args.revoke_schedule:
        revoke_schedule()
    elif args.service_smoke:
        if os.getenv('NIGHT_FACTORY_SMOKE_NO_MODELS') != '1':
            raise RuntimeError('Refusing service-smoke without NIGHT_FACTORY_SMOKE_NO_MODELS=1')
        if timer_is_enabled():
            raise RuntimeError('Timer must remain disabled during service smoke')
        with tempfile.TemporaryDirectory(prefix='nf8-service-smoke-', dir=ROOT) as td:
            Path(td, 'probe.txt').write_text('ok', encoding='utf-8')
            assert Path(td, 'probe.txt').read_text(encoding='utf-8') == 'ok'
        print(agent_sandbox_smoke())
        print('SERVICE_SMOKE_OK: writable queue, contained OpenCode CLI, no model calls')
    elif args.init_schedule_policy:
        init_schedule_policy()
    elif args.schedule_check:
        print(json.dumps(schedule_readiness(), indent=2))
    elif args.scheduled:
        task = scheduled_approval()
        approved = json.loads(SCHEDULE_POLICY.read_text(encoding='utf-8'))
        claim_scheduled_run(ROOT, task, approved['signature'])
        sys.exit(execute_queue(only_task=task, scheduled=True))
    elif args.run_task:
        if not args.task: parser.error('--run-task requires --task')
        sys.exit(execute_queue(only_task=args.task))
    elif args.inspect_repo:
        if not args.repo: parser.error('--inspect-repo requires --repo')
        print(json.dumps(inspect_git_remote(args.repo), indent=2))
    elif args.prepare_worktree:
        if not args.repo or not args.task: parser.error('--prepare-worktree requires --repo and --task')
        prepare_worktree(args.repo, args.task)
    elif args.install:
        install()
    elif args.status:
        status()
    elif args.run:
        rc = execute_queue()
        status()
        sys.exit(rc)


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print('ERROR:', str(exc), file=sys.stderr)
        sys.exit(1)
