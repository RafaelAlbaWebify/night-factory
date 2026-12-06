"""Private best-effort telemetry worker. Reads bounded internal metadata only."""
import json
import sys
from pathlib import Path
from workflow_cli import publish_telemetry

def main():
    root,task,stage,started=sys.argv[1:]
    while True:
        line=sys.stdin.buffer.readline(513)
        if not line:return
        if len(line)>512 or not line.endswith(b'\n'):return
        try:
            row=json.loads(line)
            publish_telemetry(Path(root),task,stage,started,row)
        except (OSError,ValueError,TypeError):
            continue

if __name__=='__main__':
    main()
