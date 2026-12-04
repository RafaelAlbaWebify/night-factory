"""Offline reconciliation of already committed tasks; no model invocation."""
import argparse
import fcntl
import json
import os
import sys
from pathlib import Path
import workflow_cli as runtime
import archived_v86 as v
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'autonomous-queue-v1'))
import nf_queue as q

def reconcile(root,queue,task):
    runtime.snapshot_source()
    root=runtime.secure_root(root)
    queue=Path(queue)
    if queue.is_symlink() or not queue.is_dir() or queue.stat().st_mode & 0o077:
        raise runtime.Refuse('UNSAFE_QUEUE')
    lock=queue/'worker.lock'
    if lock.is_symlink():raise runtime.Refuse('UNSAFE_WORKER_LOCK')
    with lock.open('a+') as lk:
        os.fchmod(lk.fileno(),0o600)
        fcntl.flock(lk,fcntl.LOCK_EX|fcntl.LOCK_NB)
        path=queue/'jobs'/(task+'.json')
        runtime.task_path(root,task)
        if path.is_symlink() or not path.is_file() or path.stat().st_mode & 0o077:
            raise runtime.Refuse('UNSAFE_JOB')
        job=json.loads(path.read_text())
        if job.get('schema')!='nf-queue/1' or job.get('task')!=task or job.get('authorized') is not True or job.get('status')!='needs_review' or job.get('runtime_returncode')!=0 or job.get('verify_returncode')!=2 or type(job.get('attempts_started')) is not int or job['attempts_started']<1:
            raise runtime.Refuse('NOT_ELIGIBLE_FOR_OFFLINE_RECONCILIATION')
        factory_lock=root/'.factory.lock'
        if factory_lock.is_symlink():raise runtime.Refuse('UNSAFE_FACTORY_LOCK')
        with factory_lock.open('a+') as fl:
            fcntl.flock(fl,fcntl.LOCK_EX|fcntl.LOCK_NB)
            stages=runtime.check_state(root,task)
            if len(stages)!=2 or not all(s=='completed' for s in stages.values()):
                raise runtime.Refuse('INCOMPLETE_STAGES')
            history=queue/(task+'-reconciliation-original.json')
            if history.exists() or history.is_symlink():raise runtime.Refuse('RECONCILIATION_ALREADY_RECORDED')
            q.atomic_json(history,job)
            job.update(status='accepted',verify_returncode=0,reconciled_utc=v.stamp(),reason='OFFLINE_REVERIFIED_COMMITTED_OUTPUTS')
            q.atomic_json(path,job)
            q.report(queue,job)
            print('RECONCILED',task,'NO_MODEL_CALLS')

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--root',type=Path,default=runtime.DEFAULT_ROOT)
    p.add_argument('--queue',type=Path,default=Path.home()/'.local/share/night-factory/autonomous-queue-v1/state')
    p.add_argument('--task',required=True)
    args=p.parse_args()
    reconcile(args.root,args.queue,args.task)
