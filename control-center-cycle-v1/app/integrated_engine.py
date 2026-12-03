"""V9 staging -> archived *actual* V8.6 execute_queue(), in a private temp queue.
Strict fixture-only verification. No agent, real queue, network, or systemd operations.
"""
from __future__ import annotations
import contextlib, hashlib, importlib.util, io, json, shutil, tempfile
from pathlib import Path
from typing import Callable

from bridge import check_candidate

SOURCE = Path(__file__).with_name('archived_v86.py')
PIN = '39fd119c78e87410a6e58542e1b8890916038f5bdf95158a0c354a01b75bc68b'


def load_engine():
    if hashlib.sha256(SOURCE.read_bytes()).hexdigest() != PIN:
        raise ValueError('ENGINE_SOURCE_HASH_MISMATCH')
    spec = importlib.util.spec_from_file_location('nf_v86_093_ephemeral', SOURCE)
    engine = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(engine)
    def prohibited(*_args, **_kwargs):
        raise AssertionError('EXTERNAL_EXECUTION_PROHIBITED')
    for name in ('run_model', 'binary_path', 'agent_sandbox_smoke', 'sandbox_preflight',
                 'run_sandbox_tests', 'timer_is_enabled', 'egress_gateway',
                 'run_agent_process', 'isolated_command'):
        setattr(engine, name, prohibited)
    return engine


class FixtureAdapter:
    def __init__(self, mode='success'):
        self.mode = mode
        self.calls = []
    def __call__(self, task_id, stage_id, attempt, model, prompt, work):
        self.calls.append({'stage': stage_id, 'attempt': attempt})
        if self.mode == 'failure':
            return ('other', 0, 'DETERMINISTIC_FAILURE')
        if self.mode == 'missing':
            return ('success', 0, 'MISSING_OUTPUT')
        # Read workflow from the prevalidated fixture, never from a real queue.
        stage = next(x for x in self.workflow['stages'] if x['id'] == stage_id)
        for item in stage['outputs']:
            name, kind = item['name'], item['kind']
            if kind == 'markdown':
                content = f'# Offline fixture\n\nSynthetic output for {stage_id}.\n'
            elif kind == 'json':
                content = json.dumps({'fixture': True, 'stage': stage_id}) + '\n'
            elif kind == 'python':
                content = 'FIXTURE_ONLY = True\n'
            else:
                content = f'Synthetic output for {stage_id}\n'
            (work / name).write_text(content, encoding='utf-8')
        return ('success', 0, 'SYNTHETIC_SUCCESS')


def run_stage(parent: Path, mode='success', tamper=None):
    """Explicit staging-only input; temp runtime must never escape its container."""
    spec, candidate, manifest = check_candidate(parent)
    if any(s['role'] == 'developer' or s.get('validation') for s in spec['stages']):
        return {'status': 'BLOCKED_DEVELOPER_REQUIRES_EXECUTED_ACCEPTANCE',
                'agent_executed': False, 'engine_called': False, 'stages': 0}
    engine = load_engine()
    with tempfile.TemporaryDirectory(prefix='nf093-execute-queue-') as directory:
        root = Path(directory)
        target = root / 'inbox' / 'fixture-task'
        target.mkdir(parents=True, mode=0o700)
        for item in manifest['files']:
            name = item['name']
            src = candidate / name
            if src.is_symlink() or not src.is_file():
                raise ValueError('UNSAFE_INPUT')
            shutil.copyfile(src, target/name)
        adapter = FixtureAdapter(mode)
        adapter.workflow = spec
        if tamper == 'input':
            (target/spec['inputs'][0]).write_text('altered after staging')
        with contextlib.redirect_stdout(io.StringIO()):
            result = engine.execute_queue(root=root, adapter=adapter,
                                          only_task='fixture-task', scheduled=False)
        state = json.loads((root/'factory-state.json').read_text(encoding='utf-8'))
        task = state['tasks']['fixture-task']
        stages = task.get('stages', {})
        completed = sum(x.get('status') == 'completed' for x in stages.values())
        out = root/'factory-results'/'fixture-task'
        commits = [s['id'] for s in spec['stages'] if (out/s['id']/'.commit.json').is_file()]
        # Revalidate committed outputs with engine's own integrity check.
        for idx, s in enumerate(spec['stages']):
            if s['id'] not in commits:
                continue
            signature = task['signature']
            stage_sig = hashlib.sha256((signature + ':' + str(idx) + ':' + json.dumps(s, sort_keys=True)).encode()).hexdigest()
            engine.assert_committed(out/s['id'], stage_sig)
        return {'schema':'night-factory-integrated-engine-093/1',
                'status': 'COMPLETED_FIXTURE' if result == 0 and completed == len(spec['stages']) else 'PAUSED_FIXTURE',
                'engine_exit_code': result, 'engine_called': True, 'agent_executed': False,
                'original_staging_unchanged': True, 'stages': len(spec['stages']),
                'stages_completed': completed, 'commits': commits, 'adapter_calls': adapter.calls,
                'queue_root': 'TEMPORARY_REMOVED', 'production_queue_accessed': False}
