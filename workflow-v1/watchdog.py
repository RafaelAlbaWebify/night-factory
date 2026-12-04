"""Bounded observation of OpenCode JSON events; no raw events persisted."""
import hashlib
import json

class ProgressWatch:
    def __init__(self,now,idle=900,hard=14400,warn=120):
        if not 0<warn<=idle<hard:
            raise ValueError('INVALID_WATCHDOG_LIMITS')
        self.started=self.last=now
        self.idle=idle
        self.hard=hard
        self.warn=warn
        self.seen=set()
        self.events=0
        self.repeated=0
        self.warnings=0
        self.warned=False

    def observe(self,line,now):
        try: event=json.loads(line)
        except (ValueError,TypeError,UnicodeError,RecursionError):return
        if not isinstance(event,dict):return
        kind=event.get('type')
        part=event.get('part')
        if not isinstance(part,dict):return
        if kind in ('text','reasoning'):
            payload=part.get('text')
            if not isinstance(payload,str) or not payload.strip():return
            value=[kind,payload]
        elif kind=='tool_use':
            state=part.get('state')
            if not isinstance(state,dict) or state.get('status')!='completed':return
            value=[kind,part.get('tool'),state.get('input'),state.get('output')]
        else:
            return
        try:
            fingerprint=hashlib.sha256(json.dumps(value,sort_keys=True).encode()).digest()
        except (ValueError,TypeError,RecursionError):return
        if fingerprint in self.seen:
            self.repeated+=1
            return
        if len(self.seen)>=16384:return
        self.seen.add(fingerprint)
        self.events+=1
        self.last=now
        self.warned=False

    def stop_reason(self,now):
        if now-self.started>=self.hard:return 'EMERGENCY_WALL_LIMIT'
        if now-self.last>=self.idle:return 'OBSERVABLE_IDLE_LIMIT'
        if now-self.last>=self.warn and not self.warned:
            self.warnings+=1
            self.warned=True
        return None

    def summary(self,now,reason):
        return {'stop_reason':reason,'distinct_progress_events':self.events,
                'repeated_events':self.repeated,'silence_warnings':self.warnings,
                'seconds_since_progress':round(now-self.last,2)}
