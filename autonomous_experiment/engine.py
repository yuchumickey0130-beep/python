"""Development runtime. SQLite is authoritative; no administrator browser drives time."""
import csv
import hashlib
import io
import json
import math
import random
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

TIMING_PROFILES = {
    'pilot20': dict(decision=20, result=15, rest=120),
    'standard': dict(decision=60, result=15, rest=120),
    'quick': dict(decision=5, result=5, rest=5),
}
SETTLEMENT_RULE = 'rank-weighted-fine-20261222'
SETTLEMENT_RULES = {
    'rank-reward-fine-20261221': dict(rewards={1:3000,2:1500,3:1000}, fine_from_rank=5,
                                    fine_per_investment=100),
    SETTLEMENT_RULE: dict(rewards={1:3000,2:1500,3:1000}, fine_from_rank=5,
                          fine_per_investment=10,rank_weighted=True),
}


def hypothetical_settlement(rule, rank, investments):
    """Imagined yen only; never change point wealth or create an actual payment."""
    settings = SETTLEMENT_RULES.get(rule)
    if settings is None:
        return None
    multiplier=rank if settings.get('rank_weighted') else 1
    fine_per_investment=settings['fine_per_investment']*multiplier
    if rank in settings['rewards']:
        kind, amount = 'reward', settings['rewards'][rank]
    elif rank >= settings['fine_from_rank']:
        kind, amount = 'fine', investments * fine_per_investment
    else:
        kind, amount = 'none', 0
    return dict(rule=rule,kind=kind,amount_yen=amount,
                signed_amount_yen=-amount if kind=='fine' else amount,
                fine_per_investment_yen=fine_per_investment,
                fine_unit_yen=settings['fine_per_investment'],fine_rank_multiplier=multiplier,
                hypothetical_only=True)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


class Experiment:
    def __init__(self, path):
        self.path = Path(path).resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.executescript('''
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY, code TEXT UNIQUE NOT NULL, state TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS logs (
                    session_id TEXT, stage TEXT, game INTEGER, turn INTEGER, player_id TEXT,
                    record TEXT NOT NULL,
                    PRIMARY KEY(session_id, stage, game, turn, player_id));
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY, session_id TEXT, at REAL, kind TEXT, detail TEXT);
            ''')

    @contextmanager
    def connection(self):
        db = sqlite3.connect(str(self.path), timeout=15)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA busy_timeout=15000')
        try:
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    @contextmanager
    def transaction(self, code):
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT state FROM sessions WHERE code=?', (code,)).fetchone()
            if not row:
                raise ValueError('参加コードが見つかりません。')
            state = json.loads(row['state'])
            yield db, state
            db.execute('UPDATE sessions SET state=? WHERE id=?',
                       (json.dumps(state, ensure_ascii=False), state['id']))

    def event(self, db, s, kind, detail=None, now=None):
        db.execute('INSERT INTO events(session_id,at,kind,detail) VALUES(?,?,?,?)',
                   (s['id'], time.time() if now is None else now, kind,
                    json.dumps(detail or {}, ensure_ascii=False)))

    def create(self, mode='human', rt_feedback=False, now=None, durations=None,
               timing_profile='pilot20', sound_notifications=False):
        if mode not in ('human', 'bot'):
            raise ValueError('不明な実験モードです。')
        if timing_profile not in TIMING_PROFILES:
            raise ValueError('時間設定を選び直してください。')
        if type(sound_notifications) is not bool:
            raise ValueError('切替音の設定を確認してください。')
        selected = dict(TIMING_PROFILES[timing_profile] if durations is None else durations)
        if set(selected) != {'decision','result','rest'} or any(
                type(v) not in (int,float) or not math.isfinite(v) or not 0<v<=3600
                for v in selected.values()):
            raise ValueError('時間設定が範囲外です。')
        now = time.time() if now is None else now
        code = secrets.token_hex(4).upper()
        s = dict(id=secrets.token_hex(16), code=code, seed=secrets.token_hex(16),
                 created=now, mode=mode, rt_feedback=bool(rt_feedback), phase='lobby',
                 stage='practice', game=0, turn=1, deadline=None, players=[], choices={},
                 durations=selected, timing_profile=timing_profile if durations is None else 'custom',
                 protocol_version='fixed-time-20261216',sound_notifications=sound_notifications,games=3,
                 settlement_rule=SETTLEMENT_RULE,
                 interrupted_reason=None)
        if mode == 'bot':
            s['players'] = [self.new_player(i+2, bot=True) for i in range(7)]
        with self.connection() as db:
            db.execute('INSERT INTO sessions VALUES(?,?,?)',
                       (s['id'], code, json.dumps(s, ensure_ascii=False)))
            self.event(db, s, 'created', {'mode':mode,'durations':selected,
                'timing_profile':s['timing_profile'],'sound_notifications':sound_notifications,
                'settlement_rule':s['settlement_rule']}, now)
        return code

    @staticmethod
    def new_player(number, bot=False, token=None):
        return dict(id=secrets.token_hex(8), number=number, bot=bot,
                    token_hash=digest(token) if token else None, ready=bot,
                    wealth=500., published=None, published_turn=None,
                    schedule=[], streak=0)

    @staticmethod
    def player(s, token):
        hashed = digest(token)
        for p in s['players']:
            if p['token_hash'] and secrets.compare_digest(p['token_hash'], hashed):
                return p
        raise PermissionError('参加用の認証情報を確認してください。')

    def join(self, code, participant_label=None):
        token = secrets.token_urlsafe(32)
        with self.transaction(code) as (db,s):
            required = 1 if s['mode']=='bot' else 8
            humans = [p for p in s['players'] if not p['bot']]
            if s['phase'] != 'lobby' or len(humans) >= required:
                raise ValueError('この実験回への新規参加受付は終了しています。')
            number = 1 if s['mode']=='bot' else len(humans)+1
            label = participant_label if participant_label is not None else f'P{number:02}'
            if not isinstance(label,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,32}',label):
                raise ValueError('参加者IDは半角英数字・ハイフン・アンダースコアで入力してください。')
            if any(p.get('label')==label for p in humans):
                raise ValueError('この参加者IDは既に使用されています。前回の参加情報から戻ってください。')
            p = self.new_player(number, token=token)
            p['label'] = label
            s['players'].append(p)
            self.event(db,s,'joined',{'player_id':p['id']})
        return token

    def ready(self, code, token, now=None):
        now = time.time() if now is None else now
        with self.transaction(code) as (db,s):
            if s['phase'] not in ('lobby','ready','break'):
                raise ValueError('現在は準備確認の段階ではありません。')
            p = self.player(s,token)
            p['ready'] = True
            self.event(db,s,'ready',{'player_id':p['id']},now)
            self.advance(db,s,now)

    def start_game(self, db, s, now):
        for p in s['players']:
            p.update(wealth=500., published=None, published_turn=None, streak=0)
            gaps = [2,3,4,5]
            rng = random.Random(digest(f"{s['seed']}:{s['stage']}:{s['game']}:{p['id']}:schedule"))
            rng.shuffle(gaps)
            schedule, current = [1], 1
            for gap in gaps:
                current += gap
                schedule.append(current)
            p['schedule'] = schedule
        s['turn'] = 1
        self.decision(db,s,now)

    def decision(self, db, s, now):
        s.update(phase='decision', choices={}, result_confirmed=[],
                 deadline=now+s['durations']['decision'], phase_started=now)
        for p in s['players']:
            if p['bot']:
                # A declared synthetic baseline, NOT the fitted M5-RD model.
                rng = random.Random(digest(f"{s['seed']}:{s['stage']}:{s['game']}:{s['turn']}:{p['id']}:choice"))
                s['choices'][p['id']] = dict(choice=int(rng.random()<0.7975198763),
                                             rt=None, received=now, source='bot')
        self.event(db,s,'decision_started',{'stage':s['stage'],'game':s['game'],'turn':s['turn']},now)

    def submit(self, code, token, game, turn, stage, choice, rt, now=None):
        now = time.time() if now is None else now
        if type(choice) is not int or choice not in (0,1):
            raise ValueError('投資する／しないを選んでください。')
        if type(rt) not in (float,int) or not math.isfinite(rt) or rt <= 0:
            raise ValueError('判断時間が記録範囲外です。')
        with self.transaction(code) as (db,s):
            p = self.player(s,token)
            if (s['phase'],s['stage'],s['game'],s['turn']) != ('decision',stage,game,turn):
                raise ValueError('画面が更新されています。再度確認してください。')
            if rt > s['durations']['decision']:
                raise ValueError('判断時間が記録範囲外です。')
            if now >= s['deadline']:
                self.event(db,s,'late_submission',{'player_id':p['id'],'turn':turn},now)
                return False
            if rt > now-s['phase_started']+0.5:
                raise ValueError('判断時間と送信時刻が一致しません。')
            if p['id'] in s['choices']:
                return False
            s['choices'][p['id']] = dict(choice=choice,rt=float(rt),received=now,source='participant')
            self.event(db,s,'submitted',{'player_id':p['id'],'turn':turn},now)
        return True

    def finalize(self, db, s, now):
        players = sorted(s['players'],key=lambda p:p['number'])
        before = [p['wealth'] for p in players]
        investors = [p for p in players if s['choices'].get(p['id'],{}).get('choice',0)]
        rng = random.Random(digest(f"{s['seed']}:{s['stage']}:{s['game']}:{s['turn']}:winners"))
        winners = {p['id'] for p in rng.sample(investors,min(4,len(investors)))}
        for p in players:
            c = s['choices'].get(p['id'],dict(choice=0,rt=None,received=None,source='timeout'))
            fresh = p['published_turn'] == s['turn']-1
            rt, baseline, n_prior, below, notice = c['rt'],None,0,None,False
            if s['stage']=='main' and not p['bot']:
                previous = [json.loads(row[0]) for row in db.execute(
                    'SELECT record FROM logs WHERE session_id=? AND stage=? AND game=? AND player_id=? ORDER BY turn',
                    (s['id'],'main',s['game'],p['id']))]
                valid = [x['response_time'] for x in previous
                         if x['fresh_public_before']==fresh and x['response_time'] is not None]
                n_prior = len(valid)
                baseline = sum(valid)/n_prior if n_prior else None
                if s['turn'] >= 4 and rt is not None and baseline is not None:
                    below = rt < baseline
                    p['streak'] = p['streak']+1 if below else 0
                else:
                    p['streak'] = 0
                if s['turn']>=6 and p['streak']>=3:
                    notice = True
                    p['streak'] = 0
            result = 'Not Invest' if not c['choice'] else 'Success' if p['id'] in winners else 'Failure'
            old = p['wealth']
            p['wealth'] = old*(1.10 if not c['choice'] else 1.16 if p['id'] in winners else 1.)
            record = dict(session_id=s['id'],stage=s['stage'],game=s['game'],period=s['turn'],
                player_id=p['id'],player_number=p['number'],is_bot=p['bot'],
                participant_label=p.get('label',f"P{p['number']:02}"),record_status='finalized',
                timing_profile=s.get('timing_profile','legacy'),
                decision_duration_seconds=s['durations']['decision'],
                result_duration_seconds=s['durations']['result'],rest_duration_seconds=s['durations']['rest'],
                protocol_version=s.get('protocol_version','legacy-15s'),
                settlement_rule=s.get('settlement_rule'),
                intent_choice=c['choice'] if c['source']=='participant' else None,
                executed_choice=c['choice'],choice_source=c['source'],response_time=rt,
                received_at=c['received'],decision_deadline=s['deadline'],result=result,
                wealth_before=old,wealth_after=p['wealth'],group_wealths_before=before,
                visibility_condition='HIGH' if s['turn'] in p['schedule'] else 'LOW',
                fresh_public_before=fresh,last_published_wealths=p['published'],
                last_published_period=p['published_turn'],num_invested=len(investors),
                num_success=len(winners),rt_baseline_mean=baseline,rt_baseline_n=n_prior,
                rt_below_baseline=below,rt_notice_trigger=notice,
                rt_notice_shown=notice and s['rt_feedback'],result_review_time=None)
            db.execute('INSERT INTO logs VALUES(?,?,?,?,?,?)',
                (s['id'],s['stage'],s['game'],s['turn'],p['id'],json.dumps(record)))
        after = [p['wealth'] for p in players]
        for p in players:
            row = db.execute('SELECT record FROM logs WHERE session_id=? AND stage=? AND game=? AND turn=? AND player_id=?',
                (s['id'],s['stage'],s['game'],s['turn'],p['id'])).fetchone()
            record = json.loads(row[0]); record['group_wealths_after']=after
            record['rank_after']=1+sum(w>p['wealth'] for w in after)
            if s['stage']=='main' and s['turn']==16 and s.get('settlement_rule'):
                game_records=[json.loads(r[0]) for r in db.execute(
                    'SELECT record FROM logs WHERE session_id=? AND stage=? AND game=? AND player_id=?',
                    (s['id'],'main',s['game'],p['id']))]
                record['game_investment_count']=sum(
                    r.get('record_status')=='finalized' and r.get('executed_choice')==1
                    for r in game_records)
                record['hypothetical_settlement']=hypothetical_settlement(
                    s['settlement_rule'],record['rank_after'],record['game_investment_count'])
            db.execute('UPDATE logs SET record=? WHERE session_id=? AND stage=? AND game=? AND turn=? AND player_id=?',
                (json.dumps(record),s['id'],s['stage'],s['game'],s['turn'],p['id']))
            if s['turn'] in p['schedule']:
                p['published'],p['published_turn'] = after,s['turn']
        s.update(phase='result',phase_started=now,deadline=now+s['durations']['result'])
        self.event(db,s,'result_finalized',{'stage':s['stage'],'game':s['game'],'turn':s['turn']},now)

    def advance(self, db, s, now):
        phase = s['phase']
        all_ready = len(s['players'])==8 and all(p['ready'] for p in s['players'])
        if phase=='lobby' and all_ready:
            self.start_game(db,s,now)
        elif phase=='ready' and all_ready:
            self.start_game(db,s,now)
        elif phase=='decision' and now>=s['deadline']:
            self.finalize(db,s,now)
        elif phase=='result' and now>=s['deadline']:
            final_turn = 3 if s['stage']=='practice' else 16
            if s['turn'] < final_turn:
                s['turn'] += 1
                self.decision(db,s,now)
            elif s['stage']=='practice':
                s.update(stage='main',game=1,turn=1,phase='ready',deadline=None)
                for p in s['players']: p['ready']=p['bot']
            elif s['game'] < s['games']:
                s.update(phase='break',deadline=now+s['durations']['rest'])
                for p in s['players']: p['ready']=p['bot']
            else:
                s.update(phase='finished',deadline=None)
                self.event(db,s,'finished',now=now)
        elif phase=='break' and now>=s['deadline'] and all_ready:
            s['game'] += 1
            self.start_game(db,s,now)

    def tick(self, now=None):
        now = time.time() if now is None else now
        with self.connection() as db:
            codes = [r[0] for r in db.execute('SELECT code FROM sessions')]
        for code in codes:
            with self.transaction(code) as (db,s): self.advance(db,s,now)

    def interrupt_running_after_restart(self):
        with self.connection() as db:
            codes = [r[0] for r in db.execute('SELECT code FROM sessions')]
        for code in codes:
            with self.transaction(code) as (db,s):
                if s['phase'] in ('decision','result','break'):
                    self.preserve_inflight(db,s,time.time())
                    s.update(phase='interrupted',deadline=None,interrupted_reason='server_restart')
                    self.event(db,s,'interrupted_after_restart')

    def preserve_inflight(self, db, s, now):
        if s['phase']=='decision':
            for p in s['players']:
                    c=s['choices'].get(p['id'])
                    # A participant who has not responded is not labelled as a timeout on withdrawal.
                    record=dict(session_id=s['id'],stage=s['stage'],game=s['game'],period=s['turn'],
                        player_id=p['id'],player_number=p['number'],is_bot=p['bot'],
                        participant_label=p.get('label',f"P{p['number']:02}"),
                        record_status='aborted_before_result',
                        timing_profile=s.get('timing_profile','legacy'),
                        decision_duration_seconds=s['durations']['decision'],
                        result_duration_seconds=s['durations']['result'],rest_duration_seconds=s['durations']['rest'],
                        protocol_version=s.get('protocol_version','legacy-15s'),
                        settlement_rule=s.get('settlement_rule'),
                        intent_choice=c['choice'] if c and c['source']=='participant' else None,
                        executed_choice=None,choice_source=c['source'] if c else 'not_submitted_at_stop',
                        response_time=c['rt'] if c else None,received_at=c['received'] if c else None,
                        decision_deadline=s['deadline'],result=None,wealth_before=p['wealth'],wealth_after=None,
                        result_review_time=None,stopped_at=now)
                    db.execute('INSERT INTO logs VALUES(?,?,?,?,?,?)',
                        (s['id'],s['stage'],s['game'],s['turn'],p['id'],json.dumps(record)))

    def stop(self, code, token=None, administrator=False, now=None):
        """Stop a whole cohort atomically, retaining finalized and in-flight responses."""
        now=time.time() if now is None else now
        with self.transaction(code) as (db,s):
            actor=None if administrator else self.player(s,token or '')['id']
            if s['phase'] in ('finished','aborted','interrupted'):
                return False
            self.preserve_inflight(db,s,now)
            previous_phase=s['phase']
            s.update(phase='aborted',deadline=None,stopped_at=now,
                     stop_reason='administrator_stop' if administrator else 'participant_withdrew',
                     stopped_by=actor)
            self.event(db,s,'experiment_stopped',
                       {'actor':actor,'administrator':administrator,'previous_phase':previous_phase},now)
            return True

    @staticmethod
    def distribution(values):
        """Match the original anonymous histogram: width 5, origin at min, rightmost edge inclusive."""
        if values is None:
            return None
        low,high=min(values),max(values)
        count=max(1,math.ceil((high-low)/5))
        bins=[0]*count
        if high>low:
            for value in values:
                index=min(count-1,int((value-low)/5))
                bins[index]+=1
        return dict(min=low,max=high,bin_width=5,
                    bins=[dict(left=low+i*5,count=n) for i,n in enumerate(bins)] if high>low else [],
                    x_min=low if high>low else low-5,x_max=high if high>low else high+5)

    def confirm_result(self, code, token, game, turn, stage, ct, now=None):
        now = time.time() if now is None else now
        with self.transaction(code) as (db,s):
            p=self.player(s,token)
            if (s['phase'],s['stage'],s['game'],s['turn']) != ('result',stage,game,turn) or now>=s['deadline']:
                raise ValueError('確認の受付時間を過ぎています。')
            if type(ct) not in (int,float) or not math.isfinite(ct) or not 0<=ct<=s['durations']['result'] or ct>now-s['phase_started']+.5:
                raise ValueError('確認時間が記録範囲外です。')
            row=db.execute('SELECT record FROM logs WHERE session_id=? AND stage=? AND game=? AND turn=? AND player_id=?',
                           (s['id'],stage,game,turn,p['id'])).fetchone()
            record=json.loads(row[0])
            if record['result_review_time'] is None:
                record['result_review_time']=ct
                db.execute('UPDATE logs SET record=? WHERE session_id=? AND stage=? AND game=? AND turn=? AND player_id=?',
                           (json.dumps(record),s['id'],stage,game,turn,p['id']))

    def view(self, code, token, now=None):
        # Polling is read-only. A WAL snapshot keeps state and result consistent
        # without taking a write lock or rewriting the whole session on every poll.
        with self.connection() as db:
            db.execute('BEGIN')
            stored=db.execute('SELECT state FROM sessions WHERE code=?',(code,)).fetchone()
            if not stored:
                raise ValueError('参加コードが見つかりません。')
            s=json.loads(stored['state'])
            p=self.player(s,token)
            row=db.execute('SELECT record FROM logs WHERE session_id=? AND stage=? AND game=? AND turn=? AND player_id=?',
                           (s['id'],s['stage'],s['game'],s['turn'],p['id'])).fetchone()
            result=None
            if s['phase']=='result' and row:
                full=json.loads(row[0])
                result={key:full[key] for key in ['result','wealth_before','wealth_after','num_invested','num_success','result_review_time','choice_source','executed_choice']}
                result['notice']=full['rt_notice_shown']
                result['num_failed']=full['num_invested']-full['num_success']
                result['num_not_invested']=8-full['num_invested']
            next_public = next((t for t in p['schedule'] if t>=s['turn']),None)
            summary_row=db.execute('SELECT record FROM logs WHERE session_id=? AND stage=? AND game=? AND turn=16 AND player_id=?',
                                   (s['id'],'main',s['game'],p['id'])).fetchone()
            summary=None
            if summary_row:
                final=json.loads(summary_row[0])
                if final.get('rank_after') is not None:
                    summary=dict(rank=final['rank_after'],wealth=final['wealth_after'],players=8,
                                 investment_count=final.get('game_investment_count'),
                                 settlement=final.get('hypothetical_settlement'))
            return dict(code=code,mode=s['mode'],phase=s['phase'],stage=s['stage'],game=s['game'],
                turn=s['turn'],deadline=s['deadline'],server_time=time.time() if now is None else now,
                durations=s['durations'],timing_profile=s.get('timing_profile','legacy'),
                settlement_rule=s.get('settlement_rule'),
                player_number=p['number'],wealth=p['wealth'],ready=p['ready'],
                joined=len(s['players']),submitted=p['id'] in s['choices'],
                published_distribution=self.distribution(p['published']),published_turn=p['published_turn'],
                time_to_public=next_public-s['turn'] if next_public is not None else None,
                game_summary=summary,result=result)

    def sessions(self):
        with self.connection() as db:
            result=[]
            for row in db.execute('SELECT state FROM sessions ORDER BY rowid DESC'):
                s=json.loads(row[0]); n=db.execute('SELECT count(*) FROM logs WHERE session_id=?',(s['id'],)).fetchone()[0]
                result.append({k:s[k] for k in ['id','code','created','mode','phase','stage','game','turn','rt_feedback']}
                              | {'rows':n,'participants':sum(not p['bot'] for p in s['players']),
                                 'durations':s['durations'],'timing_profile':s.get('timing_profile','legacy'),
                                 'sound_notifications':s.get('sound_notifications',False),
                                 'server_time':time.time(),'deadline':s['deadline'],
                                 'ready_count':sum(not p['bot'] and p['ready'] for p in s['players']),
                                 'expected_participants':1 if s['mode']=='bot' else 8,
                                 'unready_participants':[
                                     p.get('label',f"P{p['number']:02}") for p in s['players']
                                     if not p['bot'] and not p['ready']],
                                 'settlement_rule':s.get('settlement_rule')})
            return result

    def records(self, session_id):
        with self.connection() as db:
            rows=[json.loads(r[0]) for r in db.execute('SELECT record FROM logs WHERE session_id=? ORDER BY stage,game,turn,player_id',(session_id,))]
        return rows

    def export_csv(self, session_id):
        rows=self.records(session_id)
        if not rows: return b''
        fields=list(dict.fromkeys(key for row in rows for key in row))
        output=io.StringIO(newline=''); writer=csv.DictWriter(output,fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({k:json.dumps(v,ensure_ascii=False) if isinstance(v,(dict,list)) else v for k,v in row.items()})
        return output.getvalue().encode('utf-8-sig')
