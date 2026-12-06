import json
import sys
import unittest
import tempfile
from pathlib import Path
from workflow_cli import publish_telemetry
from watchdog import ProgressWatch
from workflow_cli import accepted_verdict
from agent_tools import supervised_run

def event(text):
    return json.dumps({'type':'text','part':{'text':text}}).encode()

class WatchdogTests(unittest.TestCase):
    def test_long_progress(self):
        w=ProgressWatch(0)
        for t in range(60,14400,60):
            w.observe(event(str(t)),t)
            self.assertIsNone(w.stop_reason(t))
        self.assertEqual(w.stop_reason(14400),'EMERGENCY_WALL_LIMIT')
    def test_silence(self):
        w=ProgressWatch(0)
        self.assertIsNone(w.stop_reason(120))
        self.assertEqual(w.warnings,1)
        self.assertIsNone(w.stop_reason(899))
        self.assertEqual(w.stop_reason(900),'OBSERVABLE_IDLE_LIMIT')
    def test_repeated_does_not_reset(self):
        w=ProgressWatch(0)
        w.observe(event('same'),10)
        w.observe(event('same'),899)
        self.assertEqual(w.last,10)
        self.assertEqual(w.repeated,1)
        self.assertEqual(w.stop_reason(910),'OBSERVABLE_IDLE_LIMIT')
    def test_noise(self):
        w=ProgressWatch(0)
        for data in [b'noise',b'[]',b'{"type":"step_start"}',b'{"type":"error"}']:
            w.observe(data,800)
        self.assertEqual(w.events,0)
    def test_completed_tool(self):
        w=ProgressWatch(0)
        w.observe(json.dumps({'type':'tool_use','part':{'tool':'read','state':{'status':'completed','input':{'path':'x'},'output':'y'}}}),300)
        self.assertEqual(w.last,300)
    def test_real_child_progress(self):
        code="import time,json; print(json.dumps({'type':'text','part':{'text':'one'}}),flush=True); time.sleep(.6); print(json.dumps({'type':'text','part':{'text':'two'}}),flush=True)"
        rc,_,_,_,r=supervised_run([sys.executable,'-c',code],idle_seconds=2,hard_seconds=5,warn_seconds=1,poll_seconds=.02)
        self.assertEqual(rc,0)
        self.assertEqual(r['distinct_progress_events'],2)
    def test_real_child_idle(self):
        rc,_,_,_,r=supervised_run([sys.executable,'-c','import time;time.sleep(10)'],idle_seconds=1,hard_seconds=4,warn_seconds=.5,poll_seconds=.02)
        self.assertEqual(rc,124)
        self.assertEqual(r['stop_reason'],'OBSERVABLE_IDLE_LIMIT')
    def test_live_telemetry_and_silence(self):
        rows=[]
        rc,_,_,_,report=supervised_run([sys.executable,'-c','import time;time.sleep(10)'],
            idle_seconds=1,hard_seconds=4,warn_seconds=.5,poll_seconds=.02,
            telemetry=rows.append,telemetry_interval=.1)
        self.assertEqual(rc,124)
        self.assertTrue(any(not x['finished'] and x['silence_warnings']==1 for x in rows))
        self.assertTrue(rows[-1]['finished'])
        self.assertEqual(rows[-1]['stop_reason'],'OBSERVABLE_IDLE_LIMIT')
        self.assertEqual(rows[-1]['distinct_progress_events'],0)
    def test_telemetry_failure_does_not_stop_child(self):
        def fail(row):raise OSError('fixture')
        rc,_,_,_,report=supervised_run([sys.executable,'-c','print(123)'],
            idle_seconds=2,hard_seconds=5,warn_seconds=1,telemetry=fail)
        self.assertEqual(rc,0)
    def test_private_atomic_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for count in (1,2):
                publish_telemetry(root,'sample','dev','2026-01-01T00:00:00+00:00',{'distinct_progress_events':count})
            p=root/'.telemetry-sample-dev.json'
            self.assertEqual(p.stat().st_mode & 0o777,0o600)
            self.assertEqual(json.loads(p.read_text())['distinct_progress_events'],2)
            self.assertEqual(list(root.iterdir()),[p])
    def test_verdict(self):
        self.assertTrue(accepted_verdict({'verdict':'pass','findings':[]},'task-a'))
        self.assertTrue(accepted_verdict({'task':'task-a','verdict':'pass','findings':[]},'task-a'))
        for value in [{'task':'task-b','verdict':'pass','findings':[]},{'verdict':'pass','findings':[],'extra':True},{'verdict':'fail','findings':[]},None]:
            self.assertFalse(accepted_verdict(value,'task-a'))

if __name__=='__main__':unittest.main(verbosity=2)
