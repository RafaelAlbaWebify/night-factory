import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import reconcile

class ReconcileTests(unittest.TestCase):
    def test_offline(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)/'runtime';root.mkdir(mode=0o700)
            queue=Path(td)/'queue';queue.mkdir(mode=0o700)
            (queue/'jobs').mkdir(mode=0o700)
            path=queue/'jobs/task-a.json'
            original=dict(schema='nf-queue/1',task='task-a',authorized=True,status='needs_review',runtime_returncode=0,verify_returncode=2,attempts_started=1)
            path.write_text(json.dumps(original));path.chmod(0o600)
            with patch.object(reconcile.runtime,'check_state',return_value={'01-developer':'completed','02-review':'completed'}):
                reconcile.reconcile(root,queue,'task-a')
            self.assertEqual(json.loads(path.read_text())['status'],'accepted')
            self.assertEqual(path.stat().st_mode & 0o777,0o600)
            self.assertIn('**Estado:** accepted',(queue/'task-a-RESULTADO.md').read_text())
            self.assertEqual(json.loads((queue/'task-a-reconciliation-original.json').read_text()),original)

    def test_incomplete(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)/'runtime';root.mkdir(mode=0o700)
            queue=Path(td)/'queue';queue.mkdir(mode=0o700)
            (queue/'jobs').mkdir(mode=0o700)
            path=queue/'jobs/task-a.json'
            original=dict(schema='nf-queue/1',task='task-a',authorized=True,status='needs_review',runtime_returncode=0,verify_returncode=2,attempts_started=1)
            path.write_text(json.dumps(original));path.chmod(0o600)
            with patch.object(reconcile.runtime,'check_state',return_value={'01-developer':'completed','02-review':'paused_error'}):
                with self.assertRaises(reconcile.runtime.Refuse):reconcile.reconcile(root,queue,'task-a')
            self.assertEqual(json.loads(path.read_text()),original)

if __name__=='__main__':unittest.main(verbosity=2)
