"""Server-driven experiment runtime with local SQLite or private PostgreSQL storage."""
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
from storage import Postgres,is_postgres
from followup import FollowupMixin,winners as followup_winners
import support
import support_identity
from external_forms import load_config as load_external_forms

TIMING_PROFILES = {
    'pilot20': dict(decision=20, result=15, rest=120),
    'standard': dict(decision=60, result=15, rest=120),
    'quick': dict(decision=5, result=5, rest=5),
    'bot_self_paced': dict(decision=60, result=15, rest=120),
    'bot_collection20': dict(decision=20, result=15, rest=120),
}
SETTLEMENT_RULE = 'rank-weighted-fine-20261222'
SETTLEMENT_RULES = {
    'rank-reward-no-fine-20261228': dict(rewards={1:3000,2:1500,3:1000}, fine_from_rank=9,
                                      fine_per_investment=0),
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


class Experiment(FollowupMixin):
    def __init__(self, path, profile_bundle=None, support_rules=None, external_forms=None):
        self.database_url = str(path) if is_postgres(path) else None
        self.path = None if self.database_url else Path(path).resolve()
        self.profile_bundle = profile_bundle
        self.support_rules = support_rules
        self.external_forms = load_external_forms() if external_forms is None else external_forms
        if self.path:self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as db:
            if not self.database_url:db.execute('PRAGMA journal_mode=WAL')
            schema='''
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY, code TEXT UNIQUE NOT NULL, state TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS logs (
                    session_id TEXT, stage TEXT, game INTEGER, turn INTEGER, player_id TEXT,
                    record TEXT NOT NULL,
                    PRIMARY KEY(session_id, stage, game, turn, player_id));
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY, session_id TEXT, at REAL, kind TEXT, detail TEXT);
                CREATE TABLE IF NOT EXISTS followup_studies (
                    id TEXT PRIMARY KEY, created DOUBLE PRECISION, config TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS followup_enrolments (
                    study_id TEXT, person_id TEXT, session_id TEXT UNIQUE, created DOUBLE PRECISION,
                    PRIMARY KEY(study_id,person_id));
                CREATE TABLE IF NOT EXISTS preparation_bundles (
                    id TEXT PRIMARY KEY, created DOUBLE PRECISION, payload TEXT NOT NULL);
            '''
            # Production tables are provisioned by a separate migration. The app
            # account needs no CREATE or blanket schema privileges.
            if not self.database_url:db.executescript(schema)
            if self.profile_bundle is None and self.database_url:
                row=db.execute('SELECT payload FROM preparation_bundles ORDER BY created DESC LIMIT 1').fetchone()
                if row:self.profile_bundle=json.loads(row['payload'])

    @contextmanager
    def connection(self):
        db = Postgres(self.database_url) if self.database_url else sqlite3.connect(str(self.path), timeout=15)
        if not self.database_url:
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
            row = db.execute('SELECT state FROM sessions WHERE code=?'+(' FOR UPDATE' if self.database_url else ''), (code,)).fetchone()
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
               timing_profile=None, sound_notifications=False):
        if mode not in ('human', 'bot'):
            raise ValueError('不明な実験モードです。')
        if timing_profile is None:
            timing_profile = 'bot_collection20' if mode == 'bot' and durations is None else 'pilot20'
        elif mode == 'bot' and timing_profile == 'pilot20' and durations is None:
            timing_profile = 'bot_collection20'
        if timing_profile not in TIMING_PROFILES:
            raise ValueError('時間設定を選び直してください。')
        if timing_profile in ('bot_self_paced','bot_collection20') and mode != 'bot':
            raise ValueError('確定後に進む時間設定は、対Botモードで利用してください。')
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
                 protocol_version='bot-collection-confirm-20261229' if timing_profile=='bot_collection20' else 'bot-confirm-20261225' if timing_profile=='bot_self_paced' else 'fixed-time-20261216',
                 decision_progression='confirmed' if timing_profile in ('bot_self_paced','bot_collection20') else 'deadline',
                 sound_notifications=sound_notifications,games=3,
                 settlement_rule=SETTLEMENT_RULE,
                 interrupted_reason=None)
        if mode == 'bot':
            s['players'] = [self.new_player(i+2, bot=True) for i in range(7)]
        with self.connection() as db:
            db.execute('INSERT INTO sessions(id,code,state) VALUES(?,?,?)',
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
            if s.get('external_surveys_enabled') and s['phase']=='break' and not s.get('survey_acknowledgements',{}).get(f"game:{s['game']}"):
                raise ValueError('今回のゲーム後アンケートの送信確認を先に行ってください。')
            if s.get('study_id'):s['last_seen']=now
            p['ready'] = True
            self.event(db,s,'ready',{'player_id':p['id']},now)
            self.advance(db,s,now)

    def start_game(self, db, s, now):
        if s.get('study_id'):self.followup_prepare_game(db,s,now)
        for p in s['players']:
            p.update(wealth=500., published=None, published_turn=None, streak=0)
            if s.get('study_id'):p.pop('end_support_messages',None)
            gaps = list(s.get('public_gaps',[2,3,4,5]))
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
        if s.get('study_id'):
            if s.get('pending_support_settings'):s['support_settings']=s.pop('pending_support_settings')
            s['timing_interrupted']=False
        s.update(phase='decision', choices={}, tentative_choices={}, result_confirmed=[],
                 deadline=now+s['durations']['decision'], phase_started=now)
        histories=self.game_histories(db,s) if s.get('study_id') and s['turn']>3 else {}
        for p in s['players']:
            if p['bot']:
                if s.get('study_id'):
                    choice,prob=self.followup_bot_choice(db,s,p,histories.get(p['id'],[]))
                    s['choices'][p['id']]=dict(choice=choice,rt=None,received=now,source='bot',model_probability=prob)
                    continue
                # A declared synthetic baseline, NOT the fitted M5-RD model.
                rng = random.Random(digest(f"{s['seed']}:{s['stage']}:{s['game']}:{s['turn']}:{p['id']}:choice"))
                s['choices'][p['id']] = dict(choice=int(rng.random()<0.7975198763),
                                             rt=None, received=now, source='bot')
        if s.get('wall_clock_after_computation'):
            now=time.time();s.update(phase_started=now,deadline=now+s['durations']['decision'])
        self.event(db,s,'decision_started',{'stage':s['stage'],'game':s['game'],'turn':s['turn']},now)

    @staticmethod
    def game_histories(db,s):
        result={}
        for row in db.execute('SELECT player_id,record FROM logs WHERE session_id=? AND stage=? AND game=? ORDER BY turn',(s['id'],s['stage'],s['game'])):
            result.setdefault(row['player_id'],[]).append(json.loads(row['record']))
        return result

    def tentative(self, code, token, game, turn, stage, choice, rt, now=None):
        """Store a reversible choice; it must not advance or reveal any result."""
        now = time.time() if now is None else now
        if type(choice) is not int or choice not in (0,1):
            raise ValueError('投資する／しないを選んでください。')
        if type(rt) not in (float,int) or not math.isfinite(rt) or rt <= 0:
            raise ValueError('判断時間が記録範囲外です。')
        with self.transaction(code) as (db,s):
            p = self.player(s,token)
            if s.get('decision_progression') != 'confirmed' or p['bot']:
                raise ValueError('この実験回では仮選択を利用できません。')
            if (s['phase'],s['stage'],s['game'],s['turn']) != ('decision',stage,game,turn):
                raise ValueError('画面が更新されています。再度確認してください。')
            if now >= s['deadline']:
                return False
            if rt > s['durations']['decision'] or rt > now-s['phase_started']+0.5:
                raise ValueError('判断時間と送信時刻が一致しません。')
            entries=s.setdefault('tentative_choices',{})
            previous=entries.get(p['id'])
            if previous and rt < previous['last_rt']:
                raise ValueError('仮選択の更新時刻を確認してください。')
            entries[p['id']]=dict(choice=choice,first_choice=previous['first_choice'] if previous else choice,
                first_rt=previous['first_rt'] if previous else float(rt),last_rt=float(rt),received=now)
            if s.get('study_id'):
                s['last_seen']=now
                messages,direction=self.support_for_choice(db,s,p,choice,entries[p['id']]['first_rt'])
                entries[p['id']].update(messages=messages,rt_direction=direction)
                s['offered_groups']=sorted(set(s.get('offered_groups',[]))|{m['group'] for m in messages})
                if s.get('study_kind')!='collection':self.event(db,s,'support_offered',{'game':game,'turn':turn,'support_intensity':s.get('support_intensity'),'ids':[m['id'] for m in messages]},now)
            self.event(db,s,'tentative_selected',{'player_id':p['id'],'choice':choice},now)
        return True

    def submit(self, code, token, game, turn, stage, choice, rt, now=None):
        now = time.time() if now is None else now
        if type(choice) is not int or choice not in (0,1):
            raise ValueError('投資する／しないを選んでください。')
        if type(rt) not in (float,int) or not math.isfinite(rt) or rt <= 0:
            raise ValueError('判断時間が記録範囲外です。')
        with self.transaction(code) as (db,s):
            p = self.player(s,token)
            confirmed = s.get('decision_progression') == 'confirmed'
            single = s.get('decision_progression') == 'single'
            if (confirmed or single) and (s['stage'],s['game'],s['turn']) == (stage,game,turn) and p['id'] in s['choices']:
                return False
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
            tentative=s.get('tentative_choices',{}).get(p['id'])
            if confirmed and (not tentative or tentative['choice'] != choice or rt < tentative['last_rt']):
                raise ValueError('仮選択した内容を確認してから確定してください。')
            s['choices'][p['id']] = dict(choice=choice,
                rt=tentative['first_rt'] if confirmed else float(rt),received=now,source='participant')
            if confirmed:
                s['choices'][p['id']].update(initial_choice=tentative['first_choice'],
                    final_choice_time=float(rt),finalization_source='final_confirmation')
            elif single:
                s['choices'][p['id']].update(initial_choice=choice,final_choice_time=float(rt),finalization_source='single_selection')
            self.event(db,s,'submitted',{'player_id':p['id'],'turn':turn},now)
            if s.get('study_id'):s['last_seen']=now
            if (confirmed or single) and s['mode']=='bot':
                self.finalize(db,s,now)
        return True

    def finalize(self, db, s, now):
        players = sorted(s['players'],key=lambda p:p['number'])
        current_records={}
        histories=self.game_histories(db,s)
        if s.get('decision_progression') == 'confirmed':
            for p in players:
                tentative=s.get('tentative_choices',{}).get(p['id'])
                if not p['bot'] and p['id'] not in s['choices'] and tentative:
                    s['choices'][p['id']]=dict(choice=tentative['choice'],rt=tentative['first_rt'],
                        received=tentative['received'],source='participant',
                        initial_choice=tentative['first_choice'],final_choice_time=None,
                        finalization_source='deadline_tentative')
        before = [p['wealth'] for p in players]
        investors = [p for p in players if s['choices'].get(p['id'],{}).get('choice',0)]
        rng = random.Random(digest(f"{s['seed']}:{s['stage']}:{s['game']}:{s['turn']}:winners"))
        winners = followup_winners(investors,s['condition'],rng) if s.get('study_id') else {p['id'] for p in rng.sample(investors,min(4,len(investors)))}
        for p in players:
            c = s['choices'].get(p['id'],dict(choice=0,rt=None,received=None,source='timeout'))
            prediction=(support.prediction_state(s,p,histories.get(p['id'],[]),self.distribution)
                        if s.get('support_revision') and s['stage']=='main' and not p['bot'] else {})
            fresh = p['published_turn'] == s['turn']-1
            rt, baseline, n_prior, below, notice = c['rt'],None,0,None,False
            if s['stage']=='main' and not p['bot']:
                previous = histories.get(p['id'],[])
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
            record = dict(session_id=s['id'],session_code=s['code'],stage=s['stage'],game=s['game'],period=s['turn'],
                player_id=p['id'],player_number=p['number'],is_bot=p['bot'],
                participant_label=p.get('label',f"P{p['number']:02}"),record_status='finalized',
                timing_profile=s.get('timing_profile','legacy'),
                decision_duration_seconds=s['durations']['decision'],
                result_duration_seconds=s['durations']['result'],rest_duration_seconds=s['durations']['rest'],
                protocol_version=s.get('protocol_version','legacy-15s'),
                decision_progression=s.get('decision_progression','deadline'),
                result_progression=s.get('result_progression','deadline'),
                game_flow_revision=s.get('game_flow_revision'),
                practice_revision=s.get('practice_revision'),
                result_display_kind='game_summary' if s['stage']=='main' and s['turn']==s.get('main_turns',16) and not s.get('manual_game_summary') else 'turn_result',
                phase_timer_policy='after_computation' if s.get('wall_clock_after_computation') else 'legacy',
                initial_choice=c.get('initial_choice'),final_choice_time=c.get('final_choice_time'),
                finalization_source=c.get('finalization_source','deadline' if c['source']=='timeout' else 'submitted'),
                condition=s.get('condition','normal'),study_id=s.get('study_id'),main_turns=s.get('main_turns',16),
                entry_code=s.get('entry_code'),
                study_kind=s.get('study_kind','support' if s.get('study_id') else None),human_opponents=s.get('human_opponents'),
                fine_enabled=s.get('fine_enabled'),is_test=s.get('is_test',False),
                profile_version=s.get('profile_version'),support_rules_version=s.get('rules',{}).get('version'),
                support_revision=s.get('support_revision'),support_intensity=s.get('support_intensity'),
                support_guide=(support_identity.identity(s) or {}).get('name') if s['stage']=='main' else None,
                support_model_name=(support_identity.identity(s) or {}).get('name') if s['stage']=='main' else None,
                support_condition_name=support_identity.CONDITION_NAMES.get(s.get('support_intensity')),
                support_guide_revision=s.get('support_guide_revision'),
                support_intensity_order=s.get('support_intensity_order'),
                support_prediction_probability=prediction.get('probability'),
                support_previous_probability=prediction.get('previous_probability'),
                support_prediction_change_pp=prediction.get('change_pp'),
                support_notification_config=s.get('rules',{}).get('intensities',{}).get(s.get('support_intensity')) if not p['bot'] else None,
                prediction_model=s.get('participant_profile',{}).get('prediction',{}).get('model') if not p['bot'] else None,
                bot_model=(p.get('profile') or {}).get('bot_prediction',{}).get('model') if p['bot'] else None,
                timing_interrupted=s.get('timing_interrupted',False),
                decision_timing_interrupted=s.get('timing_interrupted',False),result_timing_interrupted=False,
                support_rt_direction=s.get('tentative_choices',{}).get(p['id'],{}).get('rt_direction'),
                support_messages=s.get('tentative_choices',{}).get(p['id'],{}).get('messages',[]),
                support_settings=s.get('support_settings') if not p['bot'] and s.get('study_kind')!='collection' else None,
                bot_source_person=(p.get('profile') or {}).get('id') if p['bot'] else None,
                bot_fixed_investment=p.get('always_invest',False),bot_model_probability=c.get('model_probability'),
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
            current_records[p['id']]=record
        after = [p['wealth'] for p in players]
        for p in players:
            record = current_records[p['id']]; record['group_wealths_after']=after
            record['rank_after']=1+sum(w>p['wealth'] for w in after)
            if s['stage']=='main' and s['turn']==s.get('main_turns',16) and s.get('settlement_rule'):
                game_records=histories.get(p['id'],[])+[record]
                record['game_investment_count']=sum(
                    r.get('record_status')=='finalized' and r.get('executed_choice')==1
                    for r in game_records)
                record['hypothetical_settlement']=hypothetical_settlement(
                    s['settlement_rule'],record['rank_after'],record['game_investment_count'])
                if s.get('study_id') and s.get('fine_enabled',True) and not p['bot'] and s['support_settings']['goal']=='最大罰金':
                    fine=max(0,-record['hypothetical_settlement']['signed_amount_yen'])
                    budget=s['support_settings']['budget'];name='BUDGET_FINAL_OK' if fine<=budget else 'BUDGET_FINAL_OVER'
                    template=next((r['text'] for r in s['rules']['scenes'] if r['id']==name),'')
                    p['end_support_messages']=[dict(id=name,group='goal',text=template.replace('{確定罰金}',str(fine)).replace('{予算額}',str(round(budget))))] if template else []
            if s['turn'] in p['schedule']:
                p['published'],p['published_turn'] = after,s['turn']
        db.executemany('INSERT INTO logs VALUES(?,?,?,?,?,?)',
            [(s['id'],s['stage'],s['game'],s['turn'],p['id'],json.dumps(current_records[p['id']])) for p in players])
        if s.get('wall_clock_after_computation'):now=time.time()
        s.update(phase='result',phase_started=now,deadline=now+s['durations']['result'])
        self.event(db,s,'result_finalized',{'stage':s['stage'],'game':s['game'],'turn':s['turn']},now)

    def advance(self, db, s, now):
        if s.get('study_id') and self.advance_followup(db,s,now):return
        phase = s['phase']
        all_ready = len(s['players'])==8 and all(p['ready'] for p in s['players'])
        if phase=='lobby' and all_ready:
            self.start_game(db,s,now)
        elif phase=='ready' and all_ready:
            self.start_game(db,s,now)
        elif phase=='decision' and now>=s['deadline']:
            self.finalize(db,s,now)
        elif phase=='result' and now>=s['deadline']:
            final_turn = 3 if s['stage']=='practice' else s.get('main_turns',16)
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
            if self.database_url:
                # Fetch only states needing advancement. Finished/paused studies
                # must not be fetched and rewritten four times per second.
                query="""SELECT code FROM sessions WHERE
                    (state::jsonb->>'phase' IN ('decision','result') AND
                     (CAST(state::jsonb->>'deadline' AS DOUBLE PRECISION)<=? OR
                      (state::jsonb->>'study_id' IS NOT NULL AND
                       CAST(state::jsonb->>'last_seen' AS DOUBLE PRECISION)<?))) OR
                    (state::jsonb->>'phase'='break' AND
                     CAST(state::jsonb->>'deadline' AS DOUBLE PRECISION)<=? AND
                     NOT EXISTS (SELECT 1 FROM jsonb_array_elements(state::jsonb->'players') p
                                 WHERE NOT COALESCE((p->>'ready')::boolean,false)))"""
                codes=[r[0] for r in db.execute(query,(now,now-15,now))]
            else:
                codes = [r[0] for r in db.execute('SELECT code FROM sessions')]
        for code in codes:
            with self.transaction(code) as (db,s): self.advance(db,s,now)

    def interrupt_running_after_restart(self):
        with self.connection() as db:
            codes = [r[0] for r in db.execute('SELECT code FROM sessions')]
        for code in codes:
            with self.transaction(code) as (db,s):
                if s['phase'] in ('decision','result','break'):
                    if s.get('study_id'):
                        self.pause_followup_state(db,s,time.time(),'server_restart')
                        continue
                    self.preserve_inflight(db,s,time.time())
                    s.update(phase='interrupted',deadline=None,interrupted_reason='server_restart')
                    self.event(db,s,'interrupted_after_restart')

    def preserve_inflight(self, db, s, now):
        if s['phase']=='decision':
            for p in s['players']:
                    c=s['choices'].get(p['id'])
                    tentative=s.get('tentative_choices',{}).get(p['id'])
                    if c is None and tentative:
                        c=dict(choice=tentative['choice'],rt=tentative['first_rt'],
                               received=tentative['received'],source='participant_tentative')
                    # A participant who has not responded is not labelled as a timeout on withdrawal.
                    record=dict(session_id=s['id'],session_code=s['code'],stage=s['stage'],game=s['game'],period=s['turn'],
                        player_id=p['id'],player_number=p['number'],is_bot=p['bot'],
                        participant_label=p.get('label',f"P{p['number']:02}"),
                        record_status='aborted_before_result',
                        timing_profile=s.get('timing_profile','legacy'),
                        decision_duration_seconds=s['durations']['decision'],
                        result_duration_seconds=s['durations']['result'],rest_duration_seconds=s['durations']['rest'],
                        protocol_version=s.get('protocol_version','legacy-15s'),
                        decision_progression=s.get('decision_progression','deadline'),
                        settlement_rule=s.get('settlement_rule'),
                        intent_choice=c['choice'] if c and c['source'] in ('participant','participant_tentative') else None,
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
            if s['phase'] in ('finished','followup_games_finished','aborted','interrupted'):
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
            if s.get('study_id'):s['last_seen']=now
            if (s['phase'],s['stage'],s['game'],s['turn']) != ('result',stage,game,turn) or now>=s['deadline']:
                raise ValueError('確認の受付時間を過ぎています。')
            if type(ct) not in (int,float) or not math.isfinite(ct) or not 0<=ct<=s['durations']['result'] or ct>now-s['phase_started']+.5:
                raise ValueError('確認時間が記録範囲外です。')
            row=db.execute('SELECT record FROM logs WHERE session_id=? AND stage=? AND game=? AND turn=? AND player_id=?',
                           (s['id'],stage,game,turn,p['id'])).fetchone()
            record=json.loads(row[0])
            if record['result_review_time'] is None:
                record['result_review_time']=ct
                if s.get('result_progression')=='confirmed' and s['mode']=='bot':record['result_exit_source']='participant_confirmation'
                db.execute('UPDATE logs SET record=? WHERE session_id=? AND stage=? AND game=? AND turn=? AND player_id=?',
                           (json.dumps(record),s['id'],stage,game,turn,p['id']))
                if s.get('result_progression')=='confirmed' and s['mode']=='bot':
                    s['deadline']=now
                    self.advance(db,s,now)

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
                           (s['id'],s['stage'],s['game'],s['turn'],p['id'])).fetchone() if s['phase']=='result' else None
            result=None
            if s['phase']=='result' and row:
                full=json.loads(row[0])
                result={key:full[key] for key in ['result','wealth_before','wealth_after','num_invested','num_success','result_review_time','choice_source','executed_choice']}
                result['notice']=full['rt_notice_shown']
                result['num_failed']=full['num_invested']-full['num_success']
                result['num_not_invested']=8-full['num_invested']
            next_public = next((t for t in p['schedule'] if t>=s['turn']),None)
            summary_row=(row if s['phase']=='result' else db.execute('SELECT record FROM logs WHERE session_id=? AND stage=? AND game=? AND turn=? AND player_id=?',
                                   (s['id'],'main',s['game'],s.get('main_turns',16),p['id'])).fetchone()) if s['stage']=='main' and s['turn']==s.get('main_turns',16) else None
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
                decision_progression=s.get('decision_progression','deadline'),
                result_progression=s.get('result_progression','deadline'),
                tentative_choice=s.get('tentative_choices',{}).get(p['id'],{}).get('choice'),
                player_number=p['number'],wealth=p['wealth'],ready=p['ready'],
                joined=len(s['players']),submitted=p['id'] in s['choices'],
                published_distribution=self.distribution(p['published']),published_turn=p['published_turn'],
                time_to_public=next_public-s['turn'] if next_public is not None else None,
                game_summary=summary,result=result,**self.followup_public_state(s,p,now))

    def sessions(self):
        with self.connection() as db:
            result=[]
            for row in db.execute('SELECT state FROM sessions ORDER BY '+('created_at' if self.database_url else 'rowid')+' DESC'):
                s=json.loads(row[0]); n=db.execute('SELECT count(*) FROM logs WHERE session_id=?',(s['id'],)).fetchone()[0]
                result.append({k:s[k] for k in ['id','code','created','mode','phase','stage','game','turn','rt_feedback']}
                              | {'rows':n,'participants':sum(not p['bot'] for p in s['players']),
                                 'durations':s['durations'],'timing_profile':s.get('timing_profile','legacy'),
                                 'decision_progression':s.get('decision_progression','deadline'),
                                 'sound_notifications':s.get('sound_notifications',False),
                                 'server_time':time.time(),'deadline':s['deadline'],
                                 'ready_count':sum(not p['bot'] and p['ready'] for p in s['players']),
                                 'expected_participants':1 if s['mode']=='bot' else 8,
                                 'unready_participants':[
                                     p.get('label',f"P{p['number']:02}") for p in s['players']
                                     if not p['bot'] and not p['ready']],
                                 'settlement_rule':s.get('settlement_rule')})
                result[-1].update(study_id=s.get('study_id'),main_turns=s.get('main_turns',16),
                                  entry_code=s.get('entry_code'),
                                  study_kind=s.get('study_kind','support' if s.get('study_id') else None),
                                  fine_enabled=s.get('fine_enabled'),is_test=s.get('is_test',False),
                                  external_surveys_enabled=s.get('external_surveys_enabled',False),
                                  survey_post_confirmed=bool(s.get('survey_acknowledgements',{}).get(f"game:{s['game']}")),
                                  questionnaire_status=s.get('questionnaire_status'),
                                  support_revision=s.get('support_revision'),support_intensity=s.get('support_intensity'),support_intensity_order=s.get('support_intensity_order'),
                                  support_guide=(support_identity.identity(s) or {}).get('name'),
                                  support_condition_name=support_identity.CONDITION_NAMES.get(s.get('support_intensity')),
                                  participant_labels=[p.get('label','') for p in s['players'] if not p['bot']])
            return result

    def records(self, session_id):
        with self.connection() as db:
            rows=[json.loads(r[0]) for r in db.execute('SELECT record FROM logs WHERE session_id=? ORDER BY stage,game,turn,player_id',(session_id,))]
        return rows

    def export_csv(self, session_id):
        rows=self.records(session_id)
        if not rows: return b''
        # Older raw logs predate the form's run-code field. Enrich the export
        # from its owning session without rewriting historical observations.
        with self.connection() as db:
            session=db.execute('SELECT code FROM sessions WHERE id=?',(session_id,)).fetchone()
        if session:
            for row in rows:row.setdefault('session_code',session['code'])
        fields=list(dict.fromkeys(key for row in rows for key in row))
        output=io.StringIO(newline=''); writer=csv.DictWriter(output,fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({k:json.dumps(v,ensure_ascii=False) if isinstance(v,(dict,list)) else v for k,v in row.items()})
        return output.getvalue().encode('utf-8-sig')
