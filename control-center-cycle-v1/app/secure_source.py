"""Read installed Night Factory state safely, without invoking V8.6."""
from __future__ import annotations
import os, stat, json, hashlib
from datetime import datetime, timezone
from pathlib import Path
from projection_core import InvalidSnapshot, MAX_STATE, project_state

STATE = Path.home() / 'ai-lab/night-queue/factory-state.json'

def read_projection(path=STATE):
    p = Path(os.path.abspath(path))
    for component in (p, *p.parents):
        try: info=component.lstat()
        except FileNotFoundError: raise InvalidSnapshot('STATE_MISSING') from None
        if stat.S_ISLNK(info.st_mode): raise InvalidSnapshot('SYMLINK_IN_STATE_PATH')
    fd=os.open(p, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        before=os.fstat(fd)
        if not stat.S_ISREG(before.st_mode): raise InvalidSnapshot('STATE_NOT_REGULAR')
        if before.st_size > MAX_STATE: raise InvalidSnapshot('STATE_TOO_LARGE')
        with os.fdopen(os.dup(fd),'rb') as f:
            data=f.read(MAX_STATE + 1)
        after=os.fstat(fd)
        if len(data)>MAX_STATE: raise InvalidSnapshot('STATE_TOO_LARGE')
        if (before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns)!=(after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns):
            raise InvalidSnapshot('STATE_CHANGED_DURING_READ')
        projection=project_state(json.loads(data))
        projection['snapshot']={'file_modified_utc':datetime.fromtimestamp(before.st_mtime,tz=timezone.utc).isoformat(timespec='seconds'), 'mode':'installed_read_only', 'not_live': True}
        return projection
    finally: os.close(fd)
