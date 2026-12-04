import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'workflow-v1'))
import workflow_cli as rt
import nf_queue as q

class RecoveryTests(unittest.TestCase):
    def test_explicit_recovery_once(self):
        with tempfile.TemporaryDirectory() as td:
            data=Path(td)/'runtime';data.mkdir(mode=0o700)
            queue=Path(td)/'queue';queue.mkdir(mode=0o700)
            task='sample'
            job=dict(schema='nf-queue/1',task=task,authorized=True,status='needs_review',runtime_returncode=2,verify_returncode=None,attempts_started=1)
            path=q.jobfile(queue,task);q.atomic_json(path,job)
            claim=data/'.call-sample-review.json'
            q.atomic_json(claim,dict(task=task,stage='review',model=rt.MODEL))
            q.atomic_json(data/'sample-acceptance.json',dict(calls=[dict(stage='review',exit_code=124)]))
            q.atomic_json(data/'factory-state.json',dict(tasks={task:dict(stages={'review':dict(attempts=[dict(reason='MODEL_TIMEOUT')])})}))
            with patch.object(rt,'DEFAULT_ROOT',data),patch.object(rt,'check_contract',return_value={'stages':[{'id':'dev'},{'id':'review'}]}),patch.object(rt,'check_state',return_value={'dev':'completed','review':'paused_error'}):
                with self.assertRaises(q.Stop):q.recover_review(queue,task,False)
                self.assertTrue(claim.exists())
                q.recover_review(queue,task,True)
                self.assertFalse(claim.exists())
                self.assertEqual(q.load(path)['status'],'queued')
                self.assertEqual(json.loads((data/'.recovery-sample/queue.json').read_text()),job)
                with self.assertRaises(q.Stop):q.recover_review(queue,task,True)

if __name__=='__main__':unittest.main(verbosity=2)
