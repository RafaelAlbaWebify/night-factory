"""V9 staging -> deterministic mock adapter. NEVER invokes a model or V8.6 runtime.

Simulated artifacts are explicitly marked. Do not use this as a test of agent execution.
"""
from __future__ import annotations
import hashlib, json, os, shutil, tempfile
from pathlib import Path
from typing import Callable
from v86_contract_validator import read_workflow, regular_file

MAX_BYTES = 1_000_000

# Exact static validation routine copied from archived V8.6; never imported from live engine.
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



def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()

def check_candidate(parent: Path):
    parent = Path(parent)
    if parent.is_symlink() or not parent.is_dir() or not parent.name.startswith('stg-'):
        raise ValueError('UNTRUSTED_STAGING_DIR')
    manifest_path = parent / 'MANIFEST.json'
    task = parent / 'candidate-task'
    if manifest_path.is_symlink() or task.is_symlink() or not manifest_path.is_file():
        raise ValueError('UNTRUSTED_MANIFEST')
    if manifest_path.stat().st_size > MAX_BYTES:
        raise ValueError('OVERSIZED_MANIFEST')
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    if not isinstance(manifest, dict) or manifest.get('schema') != 'night-factory-staging/1' or manifest.get('id') != parent.name or manifest.get('candidate_subdir') != 'candidate-task' or manifest.get('status') != 'STAGED_NOT_EXECUTABLE' or manifest.get('execution_authorized') is not False or manifest.get('queue_published') is not False:
        raise ValueError('UNTRUSTED_MANIFEST_STATE')
    spec = read_workflow(task)
    entries = manifest.get('files')
    if not isinstance(entries, list) or not entries or len(entries) != len(spec['inputs'])+1:
        raise ValueError('MANIFEST_INCOMPLETE')
    expected = {'workflow.json', *spec['inputs']}
    seen = set()
    for item in entries:
        if not isinstance(item, dict) or not {'name','sha256','bytes','purpose'}.issubset(item):
            raise ValueError('MANIFEST_ENTRY_INVALID')
        name = item['name']
        if not isinstance(name, str) or name in seen or name not in expected:
            raise ValueError('MANIFEST_ENTRY_INVALID')
        seen.add(name)
        path = task/name
        if path.is_symlink() or not path.is_file() or path.stat().st_size != item['bytes'] or digest(path) != item['sha256']:
            raise ValueError('INPUT_INTEGRITY_FAILURE')
    if seen != expected:
        raise ValueError('MANIFEST_INCOMPLETE')
    return spec, task, manifest

def fake_adapter(stage: dict, available: dict[str, bytes]) -> dict[str, bytes]:
    """Deterministic typed fixture. Never produces user-requested work."""
    outputs = {}
    for item in stage['outputs']:
        name, kind = item['name'], item['kind']
        if kind == 'markdown': data = f'# Simulated output\n\nMock output for {stage["id"]}. Not agent-authored.\n'
        elif kind == 'json': data = json.dumps({'simulation':True,'stage_id':stage['id']},sort_keys=True)+'\n'
        elif kind == 'python': data = '# Mock Python output; not run or tested\nSIMULATED = True\n'
        else: data = f'MOCK OUTPUT stage={stage["id"]}\n'
        outputs[name] = data.encode('utf-8')
    return outputs

def run(parent: Path, adapter: Callable = fake_adapter):
    """Validate staged input and simulate sequential handoff. No persistent writes."""
    spec, task, manifest = check_candidate(parent)
    report = {'schema':'night-factory-v9-bridge-report/1', 'status':'SIMULATED',
              'source_staging_id':manifest['id'], 'execution_authorized':False,
              'agent_executed':False, 'acceptance_executed':False, 'stage_results':[], 'errors':[]}
    initial = {name:(task/name).read_bytes() for name in spec['inputs']}
    available = dict(initial)
    for stage in spec['stages']:
        sid = stage['id']; result = {'id':sid,'role':stage['role'],'status':'pending','outputs':[]}
        report['stage_results'].append(result)
        if stage['role']=='developer':
            result['status']='blocked_validation'
            report['errors'].append({'stage_id':sid,'code':'DEVELOPER_REQUIRES_INDEPENDENT_EXECUTION_TESTS'})
            report['status']='BLOCKED';break
        try:
            with tempfile.TemporaryDirectory(prefix='nf-bridge-mock-') as tmp:
                root = Path(tmp)
                for name,data in available.items(): (root/name).write_bytes(data)
                raw = adapter(stage,dict(available))
                wanted={o['name'] for o in stage['outputs']}
                if not isinstance(raw,dict) or set(raw)!=wanted:
                    raise ValueError('OUTPUT_SET_MISMATCH')
                if any(not isinstance(n,str) or not isinstance(data,bytes) or len(data)>MAX_BYTES for n,data in raw.items()):
                    raise ValueError('OUTPUT_DATA_INVALID')
                # Adapter is untrusted: it can also modify supplied files in this tempdir.
                if any((root/name).read_bytes()!=data for name,data in available.items()):
                    raise ValueError('INPUT_CHANGED')
                for name, data in raw.items():
                    if (root/name).exists() or (root/name).is_symlink():
                        raise ValueError('OUTPUT_COLLISION')
                    (root/name).write_bytes(data)
                expected = set(available)|wanted
                if {p.name for p in root.iterdir()} != expected or any(p.is_symlink() or not p.is_file() for p in root.iterdir()):
                    raise ValueError('WORKSPACE_CONTENT_MISMATCH')
                for out in stage['outputs']:
                    good,_ = verify_output(root/out['name'],out['kind'])
                    if not good:raise ValueError('OUTPUT_VALIDATION_FAILED')
                # Strictly no disclosure of mock output content in results.
                for name,data in raw.items():
                    result['outputs'].append({'name':name,'sha256':hashlib.sha256(data).hexdigest(),'bytes':len(data), 'simulated':True})
                available.update(raw)
                result['status']='simulated_completed'
        except Exception as exc:
            # Even deliberate mock failures must not expose arbitrary exception strings.
            result['status']='mock_failed'
            code = str(exc) if type(exc) is ValueError and str(exc) in {'OUTPUT_SET_MISMATCH','OUTPUT_DATA_INVALID','INPUT_CHANGED','OUTPUT_COLLISION','WORKSPACE_CONTENT_MISMATCH','OUTPUT_VALIDATION_FAILED'} else 'ADAPTER_EXCEPTION'
            report['errors'].append({'stage_id':sid,'code':code})
            report['status']='FAILED';break
    if report['status']=='SIMULATED':
        report['status']='MOCK_FLOW_COMPLETED'
    report['stages_completed']=sum(x['status']=='simulated_completed' for x in report['stage_results'])
    return report
