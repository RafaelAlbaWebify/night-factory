import copy, hashlib, json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from plan_store import save_plan
from staging import stage
from bridge import check_candidate
from integrated_engine import run_stage, load_engine, SOURCE
BASE={'title':'Documentación automática de prueba','project_id':'none','objective':'Crear una guía de instalación reproducible','constraints':'Trabajo de prueba aislado, sin red ni ejecución','acceptance':'Documento Markdown con criterios verificables','stages':[{'id':'plan','name':'Planificación','inputs':'Objetivo','outputs':'guia','acceptance':'Guía completa','depends_on':[],'role':'planner','instructions':'Redactar una guía independiente de instalación con comprobaciones reproducibles y objetivas.','typed_outputs':[{'name':'guide.md','kind':'markdown'}]}]}
def sample():
    p=copy.deepcopy(BASE)
    s=p['stages'][0]
    s['role']='developer'
    s['typed_outputs']=[{'name':'app.py','kind':'python'},{'name':'test_app.py','kind':'python'}]
    s['validation']={'test_file':'test_app.py','acceptance_file':'test_accept_app.py'}
    p['input_files']=[{'name':'test_accept_app.py','purpose':'acceptance','content':'import unittest\nclass C(unittest.TestCase):\n def test_valid(self): self.assertEqual(4,2+2)\n'}]
    return p

class Integration(unittest.TestCase):
    def setUp(self):
        self.ctx=tempfile.TemporaryDirectory(prefix='nf093-test-')
        self.root=Path(self.ctx.name)
    def tearDown(self): self.ctx.cleanup()
    def prepare(self, two=True, developer=False):
        p=copy.deepcopy(sample() if developer else BASE)
        if two:
            s=copy.deepcopy(p['stages'][0])
            s['id']='write-two';s['role']='writer'
            s['instructions']='Write the second offline document and maintain previous outputs.'
            s['typed_outputs']=[{'name':'second.md','kind':'markdown'}]
            s['validation']=None
            s['depends_on']=[p['stages'][0]['id']]
            p['stages'].append(s)
        plan=save_plan(p,{'none'},self.root/'plans')
        return Path(stage(plan,self.root/'staging')['path'])
    def test_two_stage_real_engine(self):
        parent=self.prepare()
        report=run_stage(parent)
        self.assertEqual(report['status'],'COMPLETED_FIXTURE')
        self.assertEqual(report['stages_completed'],2)
        self.assertEqual(report['commits'],['plan','write-two'])
        self.assertFalse(report['agent_executed'])
    def test_source_pinned(self): self.assertIsNotNone(load_engine().execute_queue)
    def test_staging_unchanged(self):
        parent=self.prepare()
        before={p.relative_to(parent).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in parent.rglob('*') if p.is_file()}
        run_stage(parent)
        after={p.relative_to(parent).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in parent.rglob('*') if p.is_file()}
        self.assertEqual(before,after)
    def test_developer_rejected(self):
        parent=self.prepare(False,True)
        report=run_stage(parent)
        self.assertFalse(report['engine_called'])
        self.assertEqual(report['status'],'BLOCKED_DEVELOPER_REQUIRES_EXECUTED_ACCEPTANCE')
    def test_adapter_failure_pauses(self):
        parent=self.prepare()
        report=run_stage(parent, 'failure')
        self.assertEqual(report['status'],'PAUSED_FIXTURE')
        self.assertEqual(report['stages_completed'],0)
        self.assertEqual(report['commits'],[])
    def test_missing_outputs_pauses(self):
        report=run_stage(self.prepare(), 'missing')
        self.assertEqual(report['status'],'PAUSED_FIXTURE')
        self.assertEqual(report['stages_completed'],0)
    def test_tampered_staging_rejected(self):
        parent=self.prepare()
        (parent/'candidate-task'/'brief.md').write_text('TAMPERED')
        with self.assertRaisesRegex(ValueError,'INPUT_INTEGRITY_FAILURE'): run_stage(parent)
    def test_manifest_execution_flag_rejected(self):
        parent=self.prepare()
        path=parent/'MANIFEST.json'
        data=json.loads(path.read_text());data['execution_authorized']=True
        path.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, 'UNTRUSTED_MANIFEST_STATE'):run_stage(parent)
    def test_symlink_rejected(self):
        parent=self.prepare()
        p=parent/'candidate-task'/'brief.md'; p.unlink(); p.symlink_to(parent/'MANIFEST.json')
        with self.assertRaises(ValueError):run_stage(parent)

if __name__=='__main__':unittest.main(verbosity=2)
