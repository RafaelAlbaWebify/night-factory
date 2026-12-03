"""Pure validator extracted verbatim from archived V8.6 read_workflow; no coordinator imports."""
import re,json
from pathlib import Path
SAFE_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{1,48}$")
SAFE_FILE = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,78}$")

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
