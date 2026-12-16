"""Optional HOST-only phase cue. Never change system volume or require a browser."""
import json
import sys


def play_phase_cue(kind):
    if sys.platform != 'win32':
        return False
    import winsound
    winsound.PlaySound('SystemAsterisk',winsound.SND_ALIAS|winsound.SND_ASYNC|winsound.SND_NODEFAULT)
    return True


class PhaseChimes:
    def __init__(self,engine,player=None):
        self.engine=engine
        self.player=player or play_phase_cue
        with engine.connection() as db:
            self.cursor=db.execute('SELECT coalesce(max(id),0) FROM events').fetchone()[0]

    def poll(self):
        with self.engine.connection() as db:
            rows=db.execute('SELECT e.id,e.session_id,e.kind,s.state FROM events e '
              'JOIN sessions s ON s.id=e.session_id WHERE e.id>? ORDER BY e.id',(self.cursor,)).fetchall()
        played=0
        for row in rows:
            self.cursor=row['id']
            if row['kind'] not in ('decision_started','result_finalized','finished'):
                continue
            state=json.loads(row['state'])
            if not state.get('sound_notifications',False):
                continue
            error=None
            try:
                dispatched=bool(self.player(row['kind']))
            except Exception as exc:
                dispatched=False;error=type(exc).__name__
            with self.engine.connection() as db:
                self.engine.event(db,state,'host_chime_dispatch',dict(source_event_id=row['id'],
                  phase_event=row['kind'],dispatched=dispatched,error=error))
            played+=int(dispatched)
        return played
