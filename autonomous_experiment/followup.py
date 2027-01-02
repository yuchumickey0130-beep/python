"""Researcher-configured, resumable three-game support study."""
import copy
import hashlib
import hmac
import itertools
import json
import math
import random
import secrets
import time
from contextlib import contextmanager
from urllib.parse import urlencode
import support
import support_identity
from external_forms import prefilled_link

CONDITIONS=('bot_advantage','normal','human_advantage')
COMMON_STUDY='support-20270115'
COMMON_TEST_STUDY='qa-common-entry-20261228'
COLLECTION_STUDY='collection-20270115'
COLLECTION_TEST_STUDY='qa-collection-20261229'
GAME_FLOW_REVISION='normal-final-result-self-paced-20261229'
PRACTICE_REVISION='explicit-three-turn-practice-20261230'
SUPPORT_REVISION='support-abc-common-12turns-20261231'
TEST_SUPPORT_IDS=('TEST','TEST0','TEST1','TEST2')
CONDITION_NAMES={'bot_advantage':'Bot有利','normal':'通常','human_advantage':'人有利'}
TRAIT_TEXT={
 'H':('それまでの投資割合が高い場面ほど、投資を選びやすい反応','それまでの投資割合が高い場面ほど、投資を控えやすい反応'),
 'SF':('前の投資が成功した後は、失敗した後より投資を選びやすい反応','前の投資が成功した後は、失敗した後より投資を控えやすい反応'),
 'N':('直前の投資人数が多い場面ほど、投資を選びやすい反応','直前の投資人数が多い場面ほど、投資を控えやすい反応'),
 'R':('公開時点で順位が低い場面ほど、投資を選びやすい反応','公開時点で順位が低い場面ほど、投資を控えやすい反応'),
 'T':('公開時点で首位との差が大きい場面ほど、投資を選びやすい反応','公開時点で首位との差が大きい場面ほど、投資を控えやすい反応'),
 'D':('次の公開まで間がある場面ほど、投資を選びやすい反応','次の公開まで間がある場面ほど、投資を控えやすい反応'),
}


def seed(value):return hashlib.sha256(value.encode()).hexdigest()


def win_probability(condition,n):
    if not 1<=n<=8:raise ValueError('投資人数が範囲外です。')
    if n<=4:return 1.
    if condition=='normal':return 4/n
    if condition=='bot_advantage':return 4/(2*n-1)
    if condition=='human_advantage':return 1-(n-4)/(2*n-1)
    raise ValueError('抽選条件を確認してください。')


def winners(investors,condition,rng):
    if len(investors)<=4:return {p['id'] for p in investors}
    human=next((p for p in investors if not p['bot']),None)
    if human is None or condition=='normal':return {p['id'] for p in rng.sample(investors,4)}
    bots=[p for p in investors if p['bot']]
    chosen=human['id'] if rng.random()<win_probability(condition,len(investors)) else None
    result={p['id'] for p in rng.sample(bots,3 if chosen else 4)}
    if chosen:result.add(chosen)
    return result


class FollowupMixin:
    def install_support_content_revision(self,now=None):
        """Refresh future common advice without changing any trial's protocol or logs."""
        latest=self.support_rules or {}
        if not latest.get('scenes'):return 0
        now=time.time() if now is None else now
        prefixes=('C_','GOAL_','RANK_','BUDGET_','TIME_')
        timing_keys=('短時間の継続を通知','長時間の継続を通知','時間のカウント開始','時間の連続回数','時間差の絶対基準（秒）','時間差の相対基準','時間通知の最短ターン',
                     '結果確認時間の通知','結果確認時間のカウント開始','結果確認時間の連続回数','結果確認時間差の絶対基準（秒）','結果確認時間差の相対基準')
        common=[copy.deepcopy(r) for r in latest['scenes'] if r['id'].startswith(prefixes)]
        changed=0
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            rows=db.execute('SELECT code,state FROM sessions'+(' FOR UPDATE' if self.database_url else '')).fetchall()
            for row in rows:
                s=json.loads(row['state'])
                if not s.get('study_id') or s.get('study_kind')=='collection' or s['phase'] in ('aborted','finished','followup_games_finished'):continue
                old=s.get('rules',{})
                old_common=[r for r in old.get('scenes',[]) if r['id'].startswith(prefixes)]
                if (old.get('content_revision',old.get('version'))==latest['version'] and
                    {r['id']:r for r in old_common}=={r['id']:r for r in common} and
                    old.get('intro',{}).get('GAME_GOAL')==latest.get('intro',{}).get('GAME_GOAL') and
                    old.get('asset_targets')==latest.get('asset_targets') and
                    all(old.get('settings',{}).get(k)==latest.get('settings',{}).get(k) for k in timing_keys)):continue
                previous=old.get('version')
                s['support_protocol_rules_version']=s.get('support_protocol_rules_version') or previous or 'legacy-support'
                revised=copy.deepcopy(old)
                revised['scenes']=[r for r in revised.get('scenes',[]) if not r['id'].startswith(prefixes)]+copy.deepcopy(common)
                revised.setdefault('intro',{})['GAME_GOAL']=latest.get('intro',{}).get('GAME_GOAL','')
                if 'asset_targets' in latest:revised['asset_targets']=copy.deepcopy(latest['asset_targets'])
                previous_timing={k:old.get('settings',{}).get(k) for k in timing_keys}
                for k in timing_keys:
                    if k in latest.get('settings',{}):revised.setdefault('settings',{})[k]=latest['settings'][k]
                revised.update(content_revision=latest['version'],version=s['support_protocol_rules_version']+'+content-'+latest['version'].removeprefix('rulebook-'))
                s['rules']=revised
                for p in s['players']:
                    if p['bot']:continue
                    tentative=s.get('tentative_choices',{}).get(p['id'])
                    if tentative and (s['phase']=='decision' or (s['phase']=='paused' and s.get('paused_phase')=='decision')):
                        messages,direction=self.support_for_choice(db,s,p,tentative['choice'],tentative['first_rt'])
                        tentative.update(messages=messages,rt_direction=direction)
                        s['offered_groups']=sorted(set(s.get('offered_groups',[]))|{m['group'] for m in messages})
                self.event(db,s,'support_content_updated',dict(previous_version=previous,version=revised['version'],
                    content_source=latest['version'],stage=s['stage'],game=s['game'],turn=s['turn'],phase=s['phase'],
                    past_records_unchanged=True,protocol_unchanged=True,previous_common_scenes=old_common,previous_timing_notification_settings=previous_timing),now)
                db.execute('UPDATE sessions SET state=? WHERE code=?',(json.dumps(s,ensure_ascii=False),s['code']))
                changed+=1
        return changed

    def install_support_revision(self,now=None):
        """Update future enrolments only; existing sessions keep their frozen protocol."""
        rules=self.support_rules or {}
        if 'intensities' not in rules:return 0
        now=time.time() if now is None else now
        changed=0
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            rows=db.execute('SELECT id,config FROM followup_studies WHERE id IN (?,?)'+(' FOR UPDATE' if self.database_url else ''),(COMMON_STUDY,COMMON_TEST_STUDY)).fetchall()
            for row in rows:
                c=json.loads(row['config'])
                if c.get('support_revision')==SUPPORT_REVISION and c.get('rules',{}).get('version')==rules['version']:continue
                if c.get('kind')=='collection':continue
                c.setdefault('protocol_changes',[]).append(dict(at=now,previous_version=c['version'],previous_main_turns=c['main_turns'],previous_public_gaps=c['public_gaps'],previous_rules_version=c.get('rules',{}).get('version'),scope='future_enrolments_only'))
                protocol=rules['protocol']
                c.update(version=('SYNTHETIC-' if c['version'].startswith('SYNTHETIC') else '')+SUPPORT_REVISION,
                    support_revision=SUPPORT_REVISION,main_turns=protocol['main_turns'],public_gaps=protocol['public_gaps'],
                    durations=dict(decision=protocol['decision_seconds'],result=protocol['result_seconds'],rest=0),
                    rules=copy.deepcopy(rules),lottery_policy='normal')
                c.setdefault('support_order_cursor',0)
                db.execute('UPDATE followup_studies SET config=? WHERE id=?',(json.dumps(c,ensure_ascii=False),row['id']))
                changed+=1
        return changed

    @contextmanager
    def study(self,study_id):
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT config FROM followup_studies WHERE id=?'+(' FOR UPDATE' if self.database_url else ''),(study_id,)).fetchone()
            if not row:raise ValueError('案内リンクを確認してください。')
            config=json.loads(row['config'])
            yield db,config
            db.execute('UPDATE followup_studies SET config=? WHERE id=?',(json.dumps(config,ensure_ascii=False),study_id))

    def create_followup_study(self,study_id='support-20270115',now=None):
        if not self.profile_bundle or not self.support_rules:raise ValueError('研究担当者側のプロフィールと支援文の設定が必要です。')
        if study_id!='support-20270115':raise ValueError('研究用の設定を確認してください。')
        now=time.time() if now is None else now
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            existing=db.execute('SELECT config FROM followup_studies WHERE id=?',(study_id,)).fetchone()
            if not existing:
                fine_by_person={}
                for profile in self.profile_bundle['profiles']:
                    fine=profile.get('training_fine_enabled')
                    if type(fine) is not bool:
                        cohort=profile.get('cohort')
                        if cohort in ('previous','current'):fine=cohort=='current'
                        elif self.profile_bundle['version'].upper().startswith('SYNTHETIC'):fine=True
                        else:raise ValueError('学習時の罰金設定をプロフィールに登録してください。')
                    fine_by_person[profile['id']]=fine
                protocol=self.support_rules.get('protocol',{})
                config=dict(id=study_id,version='followup-normal-fine-20261228',main_turns=protocol.get('main_turns',11),games=3,public_gaps=protocol.get('public_gaps',[1,2,3,4]),practice_turns=3,practice_revision=PRACTICE_REVISION,
                    durations=dict(decision=60,result=30,rest=0),manual_game_summary=True,game_flow_revision=GAME_FLOW_REVISION,result_progression='confirmed',timing_revision='30s-results-confirm-20261229',due='2027-01-15',order_cursor=0,
                    lottery_policy='normal',fine_by_person=fine_by_person,external_surveys_enabled=True,
                    secret=secrets.token_hex(32),bundle=copy.deepcopy(self.profile_bundle),rules=copy.deepcopy(self.support_rules))
                if len(config['bundle']['profiles'])<7:raise ValueError('相手候補のモデルが不足しています。')
                db.execute('INSERT INTO followup_studies(id,created,config) VALUES(?,?,?)',(study_id,now,json.dumps(config,ensure_ascii=False)))
        self.install_support_revision(now=now)
        return self.followup_invitations(study_id)

    @staticmethod
    def invitation(config,person):
        return hmac.new(bytes.fromhex(config['secret']),('invite:'+person).encode(),hashlib.sha256).hexdigest()

    def followup_invitations(self,study_id):
        with self.study(study_id) as (db,config):
            result=[]
            for p in config['bundle']['profiles']:
                token=self.invitation(config,p['id'])
                enrol=db.execute('SELECT session_id FROM followup_enrolments WHERE study_id=? AND person_id=?',(study_id,p['id'])).fetchone()
                result.append(dict(participant_id=p['id'],relative_url='?'+urlencode(dict(study=study_id,invite=token)),started=bool(enrol)))
            return dict(study_id=study_id,due=config['due'],invitations=result)

    def followup_meta(self,study_id):
        with self.connection() as db:
            row=db.execute('SELECT config FROM followup_studies WHERE id=?',(study_id,)).fetchone()
        if not row:raise ValueError('案内リンクを確認してください。')
        c=json.loads(row['config'])
        return dict(study_id=study_id,main_turns=c['main_turns'],games=3,due=c['due'],durations=c['durations'],
            version=c['version'],conditions={'normal':'通常'} if c.get('lottery_policy')=='normal' else CONDITION_NAMES)

    def common_followup_meta(self):
        try:meta=self.followup_meta(COMMON_STUDY)
        except ValueError:return dict(enabled=False)
        return dict(meta,enabled=True)

    def create_collection_study(self,participants,study_id=COLLECTION_STUDY,now=None):
        """Freeze researcher-assigned IDs and opponents; no human model exists yet."""
        if not self.profile_bundle or len(self.profile_bundle['profiles'])<6:
            raise ValueError('対戦相手のモデルが不足しています。')
        if not isinstance(participants,dict) or not participants:
            raise ValueError('参加者IDと罰金条件を登録してください。')
        import re
        aliases=self.profile_bundle['aliases']
        for label,fine in participants.items():
            if (not isinstance(label,str) or not re.fullmatch(r'[A-Z0-9_-]{4,32}',label)
                or label in aliases or label in ('TEST','TEST0') or type(fine) is not bool):
                raise ValueError('新規参加者IDと罰金条件を確認してください。')
        if study_id not in (COLLECTION_STUDY,COLLECTION_TEST_STUDY):
            raise ValueError('データ収集の設定を確認してください。')
        test=study_id==COLLECTION_TEST_STUDY
        if test and not self.profile_bundle['version'].upper().startswith('SYNTHETIC'):
            raise ValueError('テストには架空プロフィールを使用してください。')
        now=time.time() if now is None else now
        config=dict(id=study_id,kind='collection',version=('SYNTHETIC-' if test else '')+'collection-normal-20s-20261229',
            main_turns=16,games=3,practice_turns=3,practice_revision=PRACTICE_REVISION,public_gaps=[2,3,4,5],durations=dict(decision=30,result=30,rest=0),manual_game_summary=True,game_flow_revision=GAME_FLOW_REVISION,result_progression='confirmed',timing_revision='30s-results-confirm-20261229',
            due='2027-01-15',order_cursor=0,lottery_policy='normal',fine_by_person=dict(participants),
            participants=dict(participants),external_surveys_enabled=False,secret=secrets.token_hex(32),
            bundle=copy.deepcopy(self.profile_bundle),rules={})
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            previous=db.execute('SELECT config FROM followup_studies WHERE id=?',(study_id,)).fetchone()
            if previous:
                if json.loads(previous['config']).get('participants')!=participants:
                    raise ValueError('登録済みの参加者設定は上書きできません。')
            else:
                db.execute('INSERT INTO followup_studies(id,created,config) VALUES(?,?,?)',(study_id,now,json.dumps(config,ensure_ascii=False)))
        return dict(study_id=study_id,count=len(participants))

    def start_common_followup(self,label,consent,now=None,*,researcher_managed=False):
        if not isinstance(label,str):raise ValueError('参加者IDを確認してください。')
        label=label.strip().upper()
        study=COMMON_TEST_STUDY if label in TEST_SUPPORT_IDS else COMMON_STUDY
        if label in ('TESTDATA','TESTDATA0'):study=COLLECTION_TEST_STUDY
        elif study==COMMON_STUDY:
            with self.connection() as db:
                row=db.execute('SELECT config FROM followup_studies WHERE id=?',(COLLECTION_STUDY,)).fetchone()
            if row and label in json.loads(row['config']).get('participants',{}):study=COLLECTION_STUDY
        return self.start_followup(study,'',label,consent,now=now,common_entry=True,researcher_managed=researcher_managed)

    def protocol_entries(self):
        """Administrator-only list: several independent entry codes stay active."""
        result=[]
        with self.connection() as db:
            rows=db.execute('SELECT id,config FROM followup_studies WHERE id IN (?,?,?,?)',
                (COMMON_STUDY,COMMON_TEST_STUDY,COLLECTION_STUDY,COLLECTION_TEST_STUDY)).fetchall()
        for row in rows:
            c=json.loads(row['config'])
            for code,item in c.get('entry_codes',{}).items():
                result.append(dict(entry_code=code,study_id=row['id'],kind=item['kind'],
                    fine_enabled=item.get('fine_enabled'),is_test=c['version'].startswith('SYNTHETIC'),
                    main_turns=c['main_turns'],games=3,durations=c['durations'],created=item['created']))
        return sorted(result,key=lambda r:r['created'],reverse=True)

    def create_protocol_entry(self,kind,fine_enabled=None,is_test=False,now=None):
        if kind not in ('collection','support') or type(is_test) is not bool:
            raise ValueError('実施内容を選び直してください。')
        if kind=='collection' and type(fine_enabled) is not bool:
            raise ValueError('罰金条件を選んでください。')
        study_id=(COLLECTION_TEST_STUDY if is_test else COLLECTION_STUDY) if kind=='collection' else (COMMON_TEST_STUDY if is_test else COMMON_STUDY)
        now=time.time() if now is None else now
        code=('D-' if kind=='collection' else 'S-')+secrets.token_hex(4).upper()
        with self.study(study_id) as (_,c):
            if is_test and not c['bundle']['version'].upper().startswith('SYNTHETIC'):
                raise ValueError('テストには架空プロフィールが必要です。')
            if kind=='collection':c['decision_progression']='single'
            c.setdefault('entry_codes',{})[code]=dict(kind=kind,fine_enabled=fine_enabled if kind=='collection' else None,created=now)
        return next(r for r in self.protocol_entries() if r['entry_code']==code)

    def start_protocol(self,entry_code,label,consent=None,now=None):
        if not isinstance(entry_code,str) or not isinstance(label,str):raise ValueError('参加コードとIDを確認してください。')
        code=entry_code.strip().upper()
        entry=next((r for r in self.protocol_entries() if r['entry_code']==code),None)
        if entry:return self.start_followup(entry['study_id'],'',label,None,now=now,entry_code=code,researcher_managed=True)
        # Ordinary eight-human rooms retain their original participant codes.
        return dict(code=code,token=self.join(code,label),resumed=False)

    def start_followup(self,study_id,invite,label,consent,now=None,*,common_entry=False,entry_code=None,researcher_managed=False):
        live_clock=now is None
        now=time.time() if now is None else now
        if not researcher_managed and consent is not True:raise ValueError('説明を確認し、参加と研究利用への同意を選んでください。')
        if not isinstance(label,str) or not isinstance(invite,str):raise ValueError('案内リンクと参加者IDを確認してください。')
        token=secrets.token_urlsafe(32)
        with self.study(study_id) as (db,c):
            normalized=label.strip().upper()
            collection=c.get('kind')=='collection'
            entry=c.get('entry_codes',{}).get(entry_code) if entry_code else None
            if entry_code:
                if not entry:raise ValueError('参加コードを確認してください。')
                if collection:
                    import re
                    test=c['version'].startswith('SYNTHETIC')
                    valid=(normalized in ('TESTDATA','TESTDATA0')) if test else bool(re.fullmatch(r'[A-Z][A-Z0-9]{3}',normalized)) and normalized!='TEST'
                    if not valid or normalized in c['bundle']['aliases']:raise ValueError('収集用の参加者IDを確認してください。')
                    fine=entry['fine_enabled']
                    previous=c.get('participants',{}).get(normalized)
                    if previous is not None and previous!=fine:raise ValueError('このIDに設定された罰金条件と参加コードが一致しません。')
                    c.setdefault('participants',{})[normalized]=fine;c.setdefault('fine_by_person',{})[normalized]=fine
            person=normalized if collection and normalized in c.get('participants',{}) else c['bundle']['aliases'].get(normalized)
            if entry_code:
                if not person or len(normalized)<4:raise ValueError('参加コードとIDを確認してください。')
                if study_id==COMMON_TEST_STUDY and normalized not in TEST_SUPPORT_IDS:raise ValueError('テスト用IDを使ってください。')
            elif common_entry:
                # Shared entry accepts the distributed full ID, not a one-letter alias.
                allowed=c.get('participants',{}) if collection else {p['id'] for p in c['bundle']['profiles']}
                valid=(study_id in (COMMON_STUDY,COMMON_TEST_STUDY,COLLECTION_STUDY,COLLECTION_TEST_STUDY) and len(normalized)>=4 and person in allowed)
                if study_id==COMMON_TEST_STUDY:
                    valid=valid and normalized in TEST_SUPPORT_IDS and c['version'].startswith('SYNTHETIC')
                if study_id==COLLECTION_TEST_STUDY:
                    valid=valid and normalized in ('TESTDATA','TESTDATA0') and c['version'].startswith('SYNTHETIC')
                if not valid:raise ValueError('参加者IDを確認してください。')
            elif not person or not secrets.compare_digest(invite,self.invitation(c,person)):
                raise ValueError('案内リンクと参加者IDの組み合わせを確認してください。')
            existing=db.execute('SELECT session_id FROM followup_enrolments WHERE study_id=? AND person_id=?',(study_id,person)).fetchone()
            if existing:
                row=db.execute('SELECT state FROM sessions WHERE id=?'+(' FOR UPDATE' if self.database_url else ''),(existing['session_id'],)).fetchone()
                s=json.loads(row['state'])
                if c.get('game_flow_revision') and s.get('game_flow_revision')!=c['game_flow_revision'] and s['phase'] not in ('finished','followup_games_finished','aborted','interrupted'):
                    s.setdefault('game_boundary_changes',[]).append(dict(at=now,game=s['game'],turn=s['turn'],previous=s.get('game_flow_revision'),new=c['game_flow_revision']))
                    s.update(manual_game_summary=True,game_flow_revision=c['game_flow_revision'])
                    s['durations']['rest']=0
                    if s['phase']=='break':
                        s['deadline']=None
                        for player in s['players']:player['ready']=player['bot']
                if c.get('timing_revision') and s.get('timing_revision')!=c['timing_revision'] and s['phase'] not in ('finished','followup_games_finished','aborted','interrupted'):
                    if s['phase'] in ('decision','result'):self.pause_followup_state(db,s,now,'timing_update')
                    old=copy.deepcopy(s['durations'])
                    if s['phase']=='paused':
                        part='decision' if s['paused_phase']=='decision' else 'result'
                        spent=max(0,old[part]-s['paused_remaining'])
                        s['paused_remaining']=max(0,c['durations'][part]-spent)
                    s.setdefault('timing_changes',[]).append(dict(at=now,game=s['game'],turn=s['turn'],previous=old,new=c['durations']))
                    s.update(durations=copy.deepcopy(c['durations']),result_progression=c.get('result_progression','deadline'),timing_revision=c['timing_revision'],wall_clock_after_computation=live_clock)
                    s['protocol_version']=('SYNTHETIC-' if s.get('is_test') else '')+('collection-30s-confirm-result-20261229' if collection else 'support-60s-30s-confirm-result-20261229')
                if entry_code and s.get('entry_code')!=entry_code:
                    s['entry_code']=entry_code
                    self.event(db,s,'entry_code_used',dict(entry_code=entry_code),now)
                if entry_code and collection and s.get('is_test') and s.get('decision_progression')!='single':
                    s.setdefault('control_changes',[]).append(dict(at=now,game=s['game'],turn=s['turn'],previous=s.get('decision_progression'),new='single'))
                    s['decision_progression']='single'
                    if not c.get('timing_revision'):s['protocol_version']='SYNTHETIC-collection-single-20261229'
                    if s.get('tentative_choices'):s['legacy_tentative_choices']=copy.deepcopy(s['tentative_choices']);s['tentative_choices']={}
                p=next(p for p in s['players'] if not p['bot']);p['token_hash']=seed(token)
                if s['phase'] in ('decision','result'):self.pause_followup_state(db,s,now,'new_device')
                db.execute('UPDATE sessions SET state=? WHERE id=?',(json.dumps(s,ensure_ascii=False),s['id']))
                return dict(code=s['code'],token=token,resumed=True,study_id=study_id)
            profile=dict(id=person,ct_median=5.) if collection else next(p for p in c['bundle']['profiles'] if p['id']==person)
            if c.get('lottery_policy')=='normal':order=['normal']*3
            else:
                orders=list(itertools.permutations(CONDITIONS))
                if 'orders' not in c:
                    random.Random(c['secret']).shuffle(orders);c['orders']=[list(x) for x in orders]
                order=c['orders'][c['order_cursor']%6]
            c['order_cursor']+=1
            support_order=None
            if not collection and c.get('support_revision')==SUPPORT_REVISION:
                if 'support_orders' not in c:
                    order_rng=random.Random(c['secret']+':support-order')
                    labels=list('ABC');order_rng.shuffle(labels)
                    forward=[labels[i:]+labels[:i] for i in range(3)]
                    reverse=list(reversed(labels))
                    backward=[reverse[i:]+reverse[:i] for i in range(3)]
                    order_rng.shuffle(forward);order_rng.shuffle(backward)
                    blocks=[forward,backward];order_rng.shuffle(blocks)
                    c['support_orders']=[order for block in blocks for order in block]
                cursor=c.get('support_order_cursor',0)
                support_order=c['support_orders'][cursor%6]
                c['support_order_cursor']=cursor+1
            fine=c.get('fine_by_person',{}).get(person,True)
            practice_turns=c.get('practice_turns',0)
            s=dict(id=secrets.token_hex(16),code=secrets.token_hex(4).upper(),seed=secrets.token_hex(16),created=now,
                mode='bot',rt_feedback=False,phase=('practice_ready' if practice_turns else 'collection_setup') if collection else 'setup_primary',stage='practice' if practice_turns else 'main',game=0 if practice_turns else 1,turn=1,deadline=None,
                practice_turns=practice_turns,practice_revision=c.get('practice_revision'),
                players=[self.new_player(i+2,bot=True) for i in range(7)],choices={},tentative_choices={},
                durations=c['durations'],timing_profile='collection30-result30-20261229' if collection else 'bot_self_paced',decision_progression='single' if collection else 'confirmed',
                result_progression=c.get('result_progression','deadline'),timing_revision=c.get('timing_revision'),wall_clock_after_computation=live_clock,
                manual_game_summary=c.get('manual_game_summary',False),game_flow_revision=c.get('game_flow_revision'),
                protocol_version=('SYNTHETIC-' if c['version'].startswith('SYNTHETIC') else '')+('collection-30s-confirm-result-20261229' if collection else 'support-60s-30s-confirm-result-20261229') if c.get('result_progression')=='confirmed' else c['version'],sound_notifications=False,games=3,main_turns=c['main_turns'],
                public_gaps=c['public_gaps'],fine_enabled=fine,
                settlement_rule='rank-weighted-fine-20261222' if fine else 'rank-reward-no-fine-20261228',interrupted_reason=None,
                study_id=study_id,entry_code=entry_code,study_kind='collection' if collection else 'support',human_opponents='learned_bots',due=c['due'],condition_order=order,condition=order[0],
                is_test=c['version'].startswith('SYNTHETIC'),
                participant_profile=copy.deepcopy(profile),bot_pool=copy.deepcopy(c['bundle']['profiles']),
                rules=copy.deepcopy(c['rules']),profile_version=c['bundle']['version'],
                external_surveys_enabled=c.get('external_surveys_enabled',False),survey_acknowledgements={},support_review=[],
                last_seen=now,timing_interrupted=False,accepted_traits=[],
                consent=dict(method='researcher_managed',confirmed_in_app=False) if researcher_managed else dict(at=now,version=c['version'],method='participant_checkbox',confirmed_in_app=True),
                support_settings=dict(goal='固定しない',target=0,budget=0,main={'key':'なし'},secondary={'key':'なし'}))
            if support_order:
                s.update(support_revision=SUPPORT_REVISION,support_intensity_order=list(support_order),
                         support_intensity=support_order[0],protocol_version=c['version'],
                         support_guide_names=list(support_identity.GUIDE_NAMES),support_guide_revision=support_identity.REVISION)
            p=self.new_player(1,token=token);p['label']=label.strip();s['players'].append(p)
            db.execute('INSERT INTO sessions(id,code,state) VALUES(?,?,?)',(s['id'],s['code'],json.dumps(s,ensure_ascii=False)))
            db.execute('INSERT INTO followup_enrolments(study_id,person_id,session_id,created) VALUES(?,?,?,?)',(study_id,person,s['id'],now))
            self.event(db,s,'followup_enrolled',{'condition_order':order,'support_intensity_order':support_order,'consent_version':None if researcher_managed else c['version'],'consent_method':s['consent']['method']},now)
            return dict(code=s['code'],token=token,resumed=False,study_id=study_id)

    def reset_test_session(self,code,token,now=None):
        """Archive a synthetic run and release its enrolment slot; never delete logs."""
        now=time.time() if now is None else now
        with self.connection() as db:
            row=db.execute('SELECT state FROM sessions WHERE code=?',(code,)).fetchone()
            if not row:raise ValueError('テスト回を確認してください。')
            initial=json.loads(row['state']);self.player(initial,token)
        if not initial.get('study_id') or not initial.get('is_test'):
            raise PermissionError('最初からのやり直しはテスト回だけで利用できます。')
        with self.study(initial['study_id']) as (db,c):
            row=db.execute('SELECT state FROM sessions WHERE code=?'+(' FOR UPDATE' if self.database_url else ''),(code,)).fetchone()
            s=json.loads(row['state']);p=self.player(s,token)
            if (not s.get('is_test') or not c['version'].startswith('SYNTHETIC') or
                not c['bundle']['version'].upper().startswith('SYNTHETIC') or
                not str(s.get('profile_version','')).upper().startswith('SYNTHETIC')):
                raise PermissionError('架空プロフィールのテスト回だけをやり直せます。')
            enrol=db.execute('SELECT person_id FROM followup_enrolments WHERE study_id=? AND session_id=?',(s['study_id'],s['id'])).fetchone()
            if not enrol or str(enrol['person_id']).startswith('archived-test:'):
                raise ValueError('このテスト回は既にやり直し済みです。同じコードとIDでログインしてください。')
            person=c['bundle']['aliases'].get(p['label'].strip().upper(),p['label'].strip().upper())
            invitation=self.invitation(c,person)
            label=p['label'];entry=s.get('entry_code');study=s['study_id']
            previous_phase=s['phase']
            s.update(phase='aborted',deadline=None,test_reset_at=now,interrupted_reason='test_reset')
            p['token_hash']=seed(secrets.token_urlsafe(32))
            db.execute('UPDATE sessions SET state=? WHERE code=?',(json.dumps(s,ensure_ascii=False),code))
            db.execute('UPDATE followup_enrolments SET person_id=? WHERE study_id=? AND session_id=?',('archived-test:'+s['id'],study,s['id']))
            self.event(db,s,'test_reset',dict(previous_phase=previous_phase,game=s['game'],turn=s['turn'],records_preserved=True),now)
        result=self.start_followup(study,invitation,label,None,now=now,entry_code=entry,researcher_managed=True)
        result.update(entry_code=entry,participant_label=label,is_test=True)
        return result

    def save_setup(self,code,token,step,data,now=None):
        now=time.time() if now is None else now
        with self.transaction(code) as (db,s):
            self.player(s,token)
            if s.get('study_kind')=='collection':
                if step!='collection' or s['phase']!='collection_setup':raise ValueError('開始画面を確認してください。')
                s['last_seen']=now;self.start_game(db,s,now);return
            expected={'primary':'setup_primary','profile':'setup_profile','game':'game_setup'}
            if s.get('study_id') is None or s['phase']!=expected.get(step):raise ValueError('設定画面を確認してください。')
            if step in ('primary','game'):
                settings=support.validate_settings(data['settings'])
                if not s.get('fine_enabled',True) and settings['goal']=='最大罰金':raise ValueError('この回は罰金なしのため、別の目標を選んでください。')
                if step=='primary':settings['secondary']={'key':'なし'}
                s['support_settings']=settings
                s['last_seen']=now
                self.event(db,s,'initial_criteria_selected' if step=='primary' else 'game_settings_selected',
                           {'game':s['game'],'settings':settings},now)
                if step=='primary':
                    s['phase']='setup_profile'
                    if s.get('support_revision')==SUPPORT_REVISION:
                        s['secondary_recommendation']=self.secondary_recommendation(s)
                        s['support_settings']['secondary']=copy.deepcopy(s['secondary_recommendation']['criterion'])
                else:self.start_game(db,s,now)
            else:
                if s.get('support_revision')==SUPPORT_REVISION:
                    secondary=support.validate_criterion(data['secondary'])
                    s['support_settings']['secondary']=secondary
                    s['recommendation_completed_at']=now
                    self.event(db,s,'secondary_recommendation_selected',dict(recommended=s.get('secondary_recommendation'),selected=secondary),now)
                    s['last_seen']=now
                    if s['stage']=='practice':s.update(phase='practice_ready',deadline=None)
                    else:self.start_game(db,s,now)
                    return
                answers=data.get('traits',{})
                candidates=s['participant_profile'].get('trait_candidates',[])
                if set(answers)!={x['factor'] for x in candidates}:raise ValueError('傾向の説明への回答を確認してください。')
                if any(v not in ('合う','一部合う','合わない','判断できない') for v in answers.values()):raise ValueError('傾向の説明への回答を確認してください。')
                s['accepted_traits']=[k for k,v in answers.items() if v in ('合う','一部合う')]
                s['support_settings']['secondary']=support.validate_criterion(data['secondary'])
                self.event(db,s,'profile_response',{'traits':answers,'secondary':s['support_settings']['secondary']},now)
                s['last_seen']=now
                if s['stage']=='practice':s.update(phase='practice_ready',deadline=None)
                else:self.start_game(db,s,now)

    @staticmethod
    def secondary_recommendation(s):
        """Recommend an information category, not an invented personal threshold."""
        mapping={'H':'投資履歴','SF':'直前成否','N':'直前人数','R':'公開順位','T':'公開首位差','D':'次の公開まで'}
        main_factor=support.FACTOR.get(s['support_settings']['main']['key'])
        for candidate in s['participant_profile'].get('trait_candidates',[]):
            factor=candidate['factor']
            if factor not in mapping or factor==main_factor:continue
            key=mapping[factor];criterion=dict(key=key,action='確認のみ')
            if factor=='H':criterion.update(method='streak',trend='投資傾向',length=3)
            elif factor=='SF':criterion['result']='成功'
            else:criterion.update(operator='以上',threshold={'N':4,'R':5,'T':100,'D':2}[factor])
            return dict(factor=factor,criterion=criterion,source='saved_robust_trait_candidate',threshold_is_personal_estimate=False)
        return dict(factor=None,criterion={'key':'なし'},source='no_additional_robust_candidate',threshold_is_personal_estimate=False)

    def begin_followup_stage(self,code,token,step,now=None):
        now=time.time() if now is None else now
        with self.transaction(code) as (db,s):
            self.player(s,token)
            if not s.get('study_id') or not s.get('practice_turns'):raise ValueError('練習の設定を確認してください。')
            if step=='practice':
                if s['stage']=='practice' and s.get('practice_started_at') is not None:return
                if s['stage']!='practice' or s['phase']!='practice_ready':raise ValueError('練習の開始画面を確認してください。')
                s['practice_started_at']=now
            elif step=='main':
                if s['stage']=='main' and s.get('main_started_at') is not None:return
                if s['stage']!='practice' or s['phase']!='practice_finished':raise ValueError('練習を終えてから本番を始めてください。')
                s.update(stage='main',game=1,turn=1,main_started_at=now)
            else:raise ValueError('開始する内容を確認してください。')
            self.event(db,s,'participant_started_'+step,dict(stage=s['stage'],game=s['game']),now)
            self.start_game(db,s,now)

    @staticmethod
    def criteria_editable(s):
        return bool(s.get('study_id') and s.get('study_kind')!='collection' and
            (s['phase'] in ('game_setup','practice_ready','practice_finished') or
             (s['phase'] in ('break','game_summary') and s['game']<s['games'])))

    @staticmethod
    def goal_editable(s):
        return bool(s.get('study_id') and s.get('study_kind')!='collection' and
            (s['phase'] in ('decision','result','paused','game_setup','practice_ready','practice_finished') or
             (s['phase'] in ('break','game_summary') and s['game']<s['games'])))

    def update_support_settings(self,code,token,settings,now=None):
        now=time.time() if now is None else now
        with self.transaction(code) as (db,s):
            self.player(s,token)
            if not self.criteria_editable(s):raise ValueError('判断基準は練習の前後・ゲーム間に変更できます。ゲーム中は目標のみ変更できます。')
            settings=support.validate_settings(settings)
            if not s.get('fine_enabled',True) and settings['goal']=='最大罰金':raise ValueError('この回は罰金なしのため、別の目標を選んでください。')
            s['support_settings']=settings
            s.pop('pending_support_settings',None)
            s['settings_edit_revision']='sentence-criteria-between-games-v1'
            self.event(db,s,'criteria_changed_between_games',{'settings':settings,'stage':s['stage'],'game':s['game'],'turn':s['turn']},now)

    def update_support_goal(self,code,token,goal,now=None):
        """Change the goal without allowing an in-game criterion edit or changing RT."""
        now=time.time() if now is None else now
        with self.transaction(code) as (db,s):
            p=self.player(s,token)
            if not self.goal_editable(s):raise ValueError('この画面では目標を変更できません。')
            if s['phase']=='decision' and now>=s['deadline']:raise ValueError('画面が更新されています。再度確認してください。')
            if not isinstance(goal,dict) or set(goal)-{'goal','target','budget'}:raise ValueError('目標のみ変更できます。判断基準はゲーム間に変更してください。')
            value=support.validate_settings(dict(s['support_settings'],**goal))
            if not s.get('fine_enabled',True) and value['goal']=='最大罰金':raise ValueError('この回は罰金なしのため、別の目標を選んでください。')
            s['support_settings']=value
            if s.get('pending_support_settings'):
                # Preserve a change saved by an earlier client, but never let it
                # restore an old goal when the next decision begins.
                s['pending_support_settings'].update({k:value[k] for k in ('goal','target','budget')})
            s['last_seen']=now
            s['settings_edit_revision']='sentence-criteria-between-games-v1'
            tentative=s.get('tentative_choices',{}).get(p['id'])
            if tentative and (s['phase']=='decision' or (s['phase']=='paused' and s.get('paused_phase')=='decision')):
                messages,direction=self.support_for_choice(db,s,p,tentative['choice'],tentative['first_rt'])
                tentative.update(messages=messages,rt_direction=direction)
                s['offered_groups']=sorted(set(s.get('offered_groups',[]))|{m['group'] for m in messages})
                self.event(db,s,'support_refreshed_for_goal',{'game':s['game'],'turn':s['turn'],'ids':[m['id'] for m in messages]},now)
            self.event(db,s,'goal_changed',{'goal':{k:value[k] for k in ('goal','target','budget')},'stage':s['stage'],'game':s['game'],'turn':s['turn'],'phase':s['phase']},now)

    def followup_prepare_game(self,db,s,now):
        rng=random.Random(seed(f"{s['seed']}:{s['game']}:opponents"))
        candidates=[p for p in s['bot_pool'] if p['id']!=s['participant_profile']['id']]
        selected=rng.sample(candidates,6)
        bots=sorted([p for p in s['players'] if p['bot']],key=lambda p:p['number'])
        for bot,profile in zip(bots,selected):bot.update(profile=profile,always_invest=False)
        bots[-1].update(profile=None,always_invest=True)
        s['condition']=s['condition_order'][0 if s['stage']=='practice' else s['game']-1]
        if s.get('support_intensity_order'):
            s['support_intensity']=s['support_intensity_order'][0 if s['stage']=='practice' else s['game']-1]
        s['last_seen']=now;s['timing_interrupted']=False
        guide=support_identity.research_identity(s) if s['stage']=='main' else {}
        self.event(db,s,'followup_practice_started' if s['stage']=='practice' else 'followup_game_started',dict(condition=s['condition'],support_intensity=s.get('support_intensity'),opponents=[p['id'] for p in selected],fixed_bot=1,**{k:v for k,v in guide.items() if k!='support_intensity'}),now)

    def followup_bot_choice(self,db,s,p,history=None):
        if p.get('always_invest'):return 1,1.
        profile=p['profile']
        if s['turn']<=3:prob=profile['early_probabilities'][s['turn']-1]
        else:
            rows=history if history is not None else [json.loads(r[0]) for r in db.execute('SELECT record FROM logs WHERE session_id=? AND stage=? AND game=? AND player_id=? ORDER BY turn',(s['id'],s['stage'],s['game'],p['id']))]
            x,_=support.features(s,p,rows,self.distribution)
            prob=support.probability(profile['bot_prediction'],x)
        rng=random.Random(seed(f"{s['seed']}:{s['game']}:{s['turn']}:{p['id']}:choice"))
        return int(rng.random()<prob),prob

    def support_for_choice(self,db,s,p,choice,rt):
        if s.get('study_kind')=='collection':return [],None
        rows=[json.loads(r[0]) for r in db.execute('SELECT record FROM logs WHERE session_id=? AND stage=? AND game=? AND player_id=? ORDER BY turn',(s['id'],s['stage'],s['game'],p['id']))]
        return support.messages(s,p,rows,choice,rt,s['rules'],self.distribution)

    def pause_followup_state(self,db,s,now,reason):
        if s['phase'] not in ('decision','result'):return
        if s['phase']=='result':
            for p in s['players']:
                if p['bot']:continue
                row=db.execute('SELECT record FROM logs WHERE session_id=? AND stage=? AND game=? AND turn=? AND player_id=?',
                    (s['id'],s['stage'],s['game'],s['turn'],p['id'])).fetchone()
                if row:
                    record=json.loads(row[0]);record.update(timing_interrupted=True,result_timing_interrupted=True)
                    db.execute('UPDATE logs SET record=? WHERE session_id=? AND stage=? AND game=? AND turn=? AND player_id=?',
                        (json.dumps(record),s['id'],s['stage'],s['game'],s['turn'],p['id']))
        s['paused_phase']=s['phase'];s['paused_remaining']=max(0.,s['deadline']-now)
        s['phase']='paused';s['deadline']=None;s['timing_interrupted']=True
        self.event(db,s,'followup_paused',{'reason':reason,'from':s['paused_phase']},now)

    def presence(self,code,token,resume=False,pause=False,now=None):
        now=time.time() if now is None else now
        with self.transaction(code) as (db,s):
            self.player(s,token)
            if not s.get('study_id'):return
            s['last_seen']=now
            if pause:self.pause_followup_state(db,s,now,'participant')
            if resume and s['phase']=='paused':
                phase=s.pop('paused_phase');remaining=s.pop('paused_remaining')
                s.update(phase=phase,deadline=now+remaining,phase_started=now-(s['durations']['decision' if phase=='decision' else 'result']-remaining))
                self.event(db,s,'followup_resumed',{},now)

    def external_survey_state(self,s,p):
        enabled=s.get('external_surveys_enabled',False)
        post_url=final_url=None
        if enabled and s['phase'] in ('break','followup_games_finished'):
            post_url=prefilled_link(self.external_forms,'post_game',p['label'],s['game'],s['code'])
            if s['phase']=='followup_games_finished':
                final_url=prefilled_link(self.external_forms,'final',p['label'],s['game'],s['code'])
        ack=s.get('survey_acknowledgements',{})
        return dict(enabled=enabled,post_game_url=post_url,final_url=final_url,
            post_game_confirmed=bool(ack.get(f"game:{s['game']}")),final_confirmed=bool(ack.get('final')),
            test_bypass=s.get('is_test',False))

    def acknowledge_external_survey(self,code,token,kind,now=None,bypass=False):
        now=time.time() if now is None else now
        with self.transaction(code) as (db,s):
            p=self.player(s,token)
            if not s.get('external_surveys_enabled') or s['phase'] not in ('break','followup_games_finished'):
                raise ValueError('現在はアンケートの送信確認の段階ではありません。')
            if kind not in ('post_game','final'):raise ValueError('アンケートの種類を確認してください。')
            if bypass and not s.get('is_test'):raise ValueError('本番ではアンケートを省略できません。')
            info=self.external_survey_state(s,p)
            if kind=='final' and (s['phase']!='followup_games_finished' or not info['post_game_confirmed']):
                raise ValueError('ゲーム後アンケートの送信確認を先に行ってください。')
            if not info[kind+'_url'] and not s.get('is_test'):
                raise ValueError('フォーム準備中です。公開されるまでお待ちください。')
            key=f"game:{s['game']}" if kind=='post_game' else 'final'
            status='test_bypass' if bypass or not info[kind+'_url'] else 'self_reported'
            if key not in s.setdefault('survey_acknowledgements',{}):
                s['survey_acknowledgements'][key]=dict(at=now,status=status)
                self.event(db,s,'external_survey_confirmation',dict(kind=kind,game=s['game'],status=status),now)
            if kind=='final':s['questionnaire_status']='external_self_reported' if status=='self_reported' else 'test_bypass'

    def finish_followup_game(self,db,s,now):
        if s.get('external_surveys_enabled'):
            human=next(p for p in s['players'] if not p['bot'])
            records=[json.loads(r[0]) for r in db.execute('SELECT record FROM logs WHERE session_id=? AND stage=? AND game=? AND player_id=? ORDER BY turn',
                (s['id'],'main',s['game'],human['id']))]
            s.setdefault('support_review',[]).append(dict(game=s['game'],guide=support_identity.identity(s),turns=[dict(turn=r['period'],messages=r.get('support_messages',[])) for r in records if r.get('support_messages')]))
        s.update(phase='followup_games_finished' if s['game']==s['games'] else 'break',
                 deadline=None if s.get('manual_game_summary') or s['game']==s['games'] else now+s['durations']['rest'],game_ended_at=now)
        for p in s['players']:p['ready']=p['bot']
        if s['game']==s['games']:
            s['games_completed_at']=now;s['questionnaire_status']='external_pending' if s.get('external_surveys_enabled') else 'not_configured'

    def leave_game_summary(self,code,token,game,now=None):
        now=time.time() if now is None else now
        with self.transaction(code) as (db,s):
            self.player(s,token)
            if type(game) is not int or game!=s['game']:raise ValueError('現在のゲームを確認してください。')
            if s['phase'] in ('break','followup_games_finished') and s.get('manual_game_summary'):return
            if not s.get('study_id') or not s.get('manual_game_summary') or s['phase']!='game_summary':raise ValueError('最終結果の画面を確認してください。')
            self.event(db,s,'game_summary_next',dict(game=game),now)
            self.finish_followup_game(db,s,now)

    def advance_followup(self,db,s,now):
        phase=s['phase']
        if phase in ('decision','result') and now-s.get('last_seen',now)>15:
            self.pause_followup_state(db,s,now,'connection_inactive');return True
        if phase=='result' and s['stage']=='practice' and s.get('practice_turns') and now>=s['deadline'] and s['turn']==s['practice_turns']:
            s.update(phase='practice_finished',deadline=None,practice_completed_at=now)
            self.event(db,s,'followup_practice_completed',dict(turns=s['practice_turns']),now)
            return True
        if phase=='result' and s['stage']=='main' and now>=s['deadline'] and s['turn']==s['main_turns']:
            if s.get('manual_game_summary'):s.update(phase='game_summary',deadline=None)
            else:self.finish_followup_game(db,s,now)
            return True
        if phase=='break':
            survey_ok=not s.get('external_surveys_enabled') or s.get('survey_acknowledgements',{}).get(f"game:{s['game']}")
            if (s['deadline'] is None or now>=s['deadline']) and survey_ok and all(p['ready'] for p in s['players']):
                s.update(game=s['game']+1,phase='collection_setup' if s.get('study_kind')=='collection' else 'game_setup',deadline=None)
                s['condition']=s['condition_order'][s['game']-1]
                if s.get('pending_support_settings'):s['support_settings']=s.pop('pending_support_settings')
                if s.get('manual_game_summary'):self.start_game(db,s,now)
            return True
        return phase in ('setup_primary','setup_profile','game_setup','collection_setup','practice_ready','practice_finished','game_summary','followup_games_finished','paused')

    def followup_public_state(self,s,p,now=None):
        if not s.get('study_id'):return {}
        tentative=s.get('tentative_choices',{}).get(p['id'])
        candidates=[]
        if s['phase']=='setup_profile':
            for c in s['participant_profile'].get('trait_candidates',[]):
                pair=TRAIT_TEXT[c['factor']]
                candidates.append(dict(factor=c['factor'],text='過去のモデルでは、'+pair[0 if c['direction']>0 else 1]+'が候補として見られました。'))
        return dict(study_id=s['study_id'],entry_code=s.get('entry_code'),study_kind=s.get('study_kind','support'),is_test=s.get('is_test',False),fine_enabled=s.get('fine_enabled',True),
            support_revision=s.get('support_revision'),support_intro=s.get('rules',{}).get('intro',{}),asset_targets=s.get('rules',{}).get('asset_targets'),
            support_guide=support_identity.identity(s) if s.get('stage')!='practice' else None,
            support_guides=[support_identity.identity(s,g) for g in range(1,4)] if s.get('support_revision') and s.get('study_kind')!='collection' else [],
            next_support_guide=support_identity.identity(s,s['game']+1) if s['phase']=='break' else support_identity.identity(s,1) if s['phase']=='practice_finished' else None,
            secondary_recommendation=s.get('secondary_recommendation') if s['phase']=='setup_profile' else None,
            support_headings=dict(support.HEADINGS,**s.get('rules',{}).get('headings',{})),
            external_surveys=self.external_survey_state(s,p),support_review=s.get('support_review',[]) if s['phase']=='followup_games_finished' else [],
            due=s['due'],main_turns=s['main_turns'],practice_turns=s.get('practice_turns',0),practice_revision=s.get('practice_revision'),condition=s['condition'],manual_game_summary=s.get('manual_game_summary',False),game_flow_revision=s.get('game_flow_revision'),
            condition_name=CONDITION_NAMES[s['condition']],condition_table=[dict(n=n,human=win_probability(s['condition'],n)) for n in range(5,9)],
            support_settings=s['support_settings'],pending_support_settings=s.get('pending_support_settings'),
            end_support_messages=p.get('end_support_messages',[]),
            timing_interrupted=s.get('timing_interrupted',False),
            trait_candidates=candidates,support_messages=tentative.get('messages',[]) if tentative else [],
            questionnaire_status=s.get('questionnaire_status','not_configured'),
            settings_editable=self.criteria_editable(s),criteria_editable=self.criteria_editable(s),goal_editable=self.goal_editable(s),
            decision_elapsed=max(0,(time.time() if now is None else now)-s['phase_started']) if s['phase']=='decision' else 0)
