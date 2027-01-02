"""End-to-end synthetic study, including interruption and game completion."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs,urlsplit
from engine import Experiment
from runtime_config import read_support_rules
import support


def bundle():
    profiles=[]
    for n in range(15):
        person=f'QA{n:02}'
        model=dict(model='fixture',intercept=.6,beta={k:0 for k in support.FEATURES})
        profiles.append(dict(id=person,aliases=[person],prediction=model,bot_prediction=model,
            ct_median=5,early_probabilities=[.7,.7,.7],trait_candidates=[dict(factor='N',direction=1)]))
    return dict(version='synthetic',profiles=profiles,aliases={p['id']:p['id'] for p in profiles})


def settings():
    return dict(goal='最大罰金',target=0,budget=600,
        main=dict(key='直前人数',threshold=5,operator='以上',action='非投資'),secondary=dict(key='なし'))


class FollowupTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'synthetic.sqlite3'
        self.engine=Experiment(self.path,profile_bundle=bundle(),support_rules=read_support_rules())
        self.invites=self.engine.create_followup_study(now=0)
        with self.engine.study('support-20270115') as (_,c):
            c['external_surveys_enabled']=False
            c['practice_turns']=0  # Already-saved studies without an added practice.
            # Preserve coverage for already-saved 15-second, fixed-result sessions.
            c['durations'].update(result=15,rest=120);c['result_progression']='deadline';c['manual_game_summary']=False;c.pop('game_flow_revision',None)
    def tearDown(self):self.tmp.cleanup()
    def start(self,index=0,now=0):
        invite=self.invites['invitations'][index]
        args={k:v[0] for k,v in parse_qs(urlsplit(invite['relative_url']).query).items()}
        result=self.engine.start_followup(args['study'],args['invite'],invite['participant_id'],True,now=now)
        return result['code'],result['token'],args
    def enter_game(self,code,token,now=0):
        self.engine.save_setup(code,token,'primary',dict(settings=settings()),now=now)
        self.engine.save_setup(code,token,'profile',dict(traits={'N':'合う'},secondary={'key':'なし'}),now=now)
    def finish_turn(self,code,token):
        view=self.engine.view(code,token,now=0);start=view['deadline']-60
        self.engine.tentative(code,token,view['game'],view['turn'],'main',1,2,now=start+2)
        self.engine.submit(code,token,view['game'],view['turn'],'main',1,5,now=start+5)
        self.engine.confirm_result(code,token,view['game'],view['turn'],'main',2,now=start+7)
        result=self.engine.view(code,token,now=start+7)
        self.engine.tick(now=result['deadline'])
        return result['deadline']

    def test_settings_are_fixed_and_profile_intro_follows_primary(self):
        code,token,_=self.start()
        view=self.engine.view(code,token,now=0)
        self.assertEqual((view['phase'],view['main_turns']),('setup_primary',12))
        self.assertEqual(view['trait_candidates'],[])
        self.assertNotIn('participant_profile',view)
        self.engine.save_setup(code,token,'primary',dict(settings=settings()),now=0)
        view=self.engine.view(code,token,now=0)
        self.assertEqual(view['phase'],'setup_profile')
        self.assertEqual(view['trait_candidates'][0]['factor'],'N')

    def test_invitation_is_bound_to_identity_and_reuses_session(self):
        code,token,args=self.start()
        with self.assertRaises(ValueError):self.engine.start_followup(args['study'],args['invite'],'QA01',True,now=0)
        with self.assertRaises(ValueError):self.engine.start_followup(args['study'],args['invite'],'QA00',False,now=0)
        second=self.engine.start_followup(args['study'],args['invite'],'QA00',True,now=1)
        self.assertEqual(second['code'],code)
        self.assertEqual(len(self.engine.sessions()),1)
        with self.assertRaises(PermissionError):self.engine.view(code,token)

    def test_each_order_is_assigned_once_before_repetition(self):
        with self.engine.study('support-20270115') as (_,c):c['lottery_policy']='legacy_three'
        orders=[]
        for n in range(6):
            code,_,_=self.start(n)
            with self.engine.transaction(code) as (_,s):orders.append(tuple(s['condition_order']))
        self.assertEqual(len(set(orders)),6)

    def test_new_study_uses_normal_lottery_for_all_three_games(self):
        code,_,_=self.start()
        with self.engine.transaction(code) as (_,s):self.assertEqual(s['condition_order'],['normal']*3)

    def test_common_entry_uses_full_id_and_reuses_the_same_progress(self):
        with self.engine.study('support-20270115') as (_,c):
            c['bundle']['aliases'].update(OLD00='QA00',Q='QA00')
        first=self.engine.start_common_followup(' qa00 ',True,now=0)
        self.enter_game(first['code'],first['token'])
        self.engine.tentative(first['code'],first['token'],1,1,'main',1,2,now=2)
        with self.engine.transaction(first['code']) as (_,s):original=copy.deepcopy(s['choices'])
        second=self.engine.start_common_followup('OLD00',True,now=3)
        self.assertEqual(second['code'],first['code'])
        self.assertTrue(second['resumed'])
        self.assertEqual(second['study_id'],'support-20270115')
        view=self.engine.view(second['code'],second['token'],now=3)
        self.assertEqual((view['phase'],view['tentative_choice']),('paused',1))
        with self.engine.transaction(first['code']) as (_,s):self.assertEqual(s['choices'],original)
        self.assertEqual(len(self.engine.sessions()),1)
        for label in ['Q','UNKNOWN','',None]:
            with self.assertRaises(ValueError):self.engine.start_common_followup(label,True,now=4)
        with self.assertRaises(ValueError):self.engine.start_common_followup('QA00',False,now=4)

    def test_common_test_id_is_synthetic_and_separate_from_participants(self):
        from followup import COMMON_TEST_STUDY
        with self.engine.study('support-20270115') as (_,c):config=copy.deepcopy(c)
        config.update(id=COMMON_TEST_STUDY,version='SYNTHETIC-COMMON')
        config['bundle']['profiles'][0]['id']='TEST'
        config['bundle']['aliases']={'TEST':'TEST'}
        with self.engine.connection() as db:
            db.execute('INSERT INTO followup_studies(id,created,config) VALUES(?,?,?)',
                       (COMMON_TEST_STUDY,0,json.dumps(config)))
        result=self.engine.start_common_followup('test',True,now=0)
        view=self.engine.view(result['code'],result['token'],now=0)
        self.assertEqual(view['study_id'],COMMON_TEST_STUDY)
        self.assertTrue(view['is_test'])
        self.assertFalse(any(x['started'] for x in self.engine.followup_invitations('support-20270115')['invitations']))

    def test_common_meta_has_no_models_ids_or_invitation_credentials(self):
        meta=self.engine.common_followup_meta()
        self.assertTrue(meta['enabled'])
        self.assertEqual(meta['main_turns'],12)
        text=json.dumps(meta)
        for private in ['QA00','secret','profiles','invite','intercept']:self.assertNotIn(private,text)

    def test_opponents_exclude_self_and_include_one_fixed_bot(self):
        code,token,_=self.start();self.enter_game(code,token)
        with self.engine.transaction(code) as (_,s):
            bots=[p for p in s['players'] if p['bot']]
            self.assertEqual(sum(p['always_invest'] for p in bots),1)
            ids=[p['profile']['id'] for p in bots if p['profile']]
            self.assertEqual(len(set(ids)),6);self.assertNotIn('QA00',ids)
            self.assertEqual(s['choices'][bots[-1]['id']]['choice'],1)
            self.assertEqual(s['public_gaps'],[1,2,3,4])
        before=self.engine.view(code,token,now=0)
        self.engine.view(code,token,now=0)
        self.assertEqual(before['condition'],self.engine.view(code,token,now=0)['condition'])

    def test_closed_browser_pauses_and_reentry_does_not_reroll(self):
        code,token,args=self.start();self.enter_game(code,token)
        with self.engine.transaction(code) as (_,s):original=copy.deepcopy(s['choices'])
        self.engine.tick(now=16)
        self.assertEqual(self.engine.view(code,token,now=16)['phase'],'paused')
        self.assertEqual(len(self.engine.records(self.engine.sessions()[0]['id'])),0)
        reopened=Experiment(self.path,profile_bundle=bundle(),support_rules=read_support_rules())
        result=reopened.start_followup(args['study'],args['invite'],'QA00',True,now=100)
        reopened.presence(code,result['token'],resume=True,now=101)
        with reopened.transaction(code) as (_,s):self.assertEqual(s['choices'],original)
        self.assertEqual(reopened.view(code,result['token'],now=101)['deadline'],145)

    def test_restart_preserves_inflight_without_inventing_records(self):
        code,token,_=self.start();self.enter_game(code,token)
        self.engine.tentative(code,token,1,1,'main',1,2,now=2)
        self.engine.interrupt_running_after_restart()
        view=self.engine.view(code,token)
        self.assertEqual((view['phase'],view['tentative_choice']),('paused',1))
        self.assertEqual(self.engine.records(self.engine.sessions()[0]['id']),[])

    def test_criteria_are_locked_throughout_the_game_but_goals_can_change(self):
        code,token,_=self.start();self.enter_game(code,token)
        changed=settings();changed['budget']=0
        with self.assertRaises(ValueError):self.engine.update_support_settings(code,token,changed,now=1)
        self.engine.tentative(code,token,1,1,'main',1,2,now=2)
        with self.assertRaises(ValueError):self.engine.update_support_settings(code,token,changed,now=3)
        self.engine.update_support_goal(code,token,dict(goal='最大罰金',budget=0),now=3)
        self.assertEqual(self.engine.view(code,token,now=3)['support_settings']['budget'],0)
        self.engine.submit(code,token,1,1,'main',1,5,now=5)
        with self.assertRaises(ValueError):self.engine.update_support_settings(code,token,changed,now=6)
        self.engine.confirm_result(code,token,1,1,'main',2,now=7)
        self.engine.tick(now=20)
        self.assertEqual(self.engine.view(code,token)['support_settings']['budget'],0)

    def test_three_games_are_persisted_without_a_questionnaire(self):
        code,token,_=self.start();self.enter_game(code,token)
        for game in [1,2,3]:
            for _ in range(12):end=self.finish_turn(code,token)
            view=self.engine.view(code,token,now=end)
            self.assertEqual(view['phase'],'followup_games_finished' if game==3 else 'break')
            self.assertEqual(view['game_summary']['investment_count'],12)
            if game<3:
                self.engine.ready(code,token,now=end+2)
                self.engine.tick(now=end+120)
                self.assertEqual(self.engine.view(code,token)['phase'],'game_setup')
                self.engine.save_setup(code,token,'game',dict(settings=settings()),now=end+121)
        view=self.engine.view(code,token)
        self.assertEqual(view['phase'],'followup_games_finished')
        self.assertEqual(view['questionnaire_status'],'not_configured')
        self.assertNotIn('survey',view)
        sid=self.engine.sessions()[0]['id']
        records=self.engine.records(sid)
        self.assertEqual(len(records),3*12*8)
        self.assertTrue(all(x['main_turns']==12 for x in records))
        self.assertTrue(all(x['profile_version']=='synthetic' for x in records))
        self.assertTrue(all(x['support_rules_version']==read_support_rules()['version'] for x in records))
        early=[r for r in records if not r['is_bot'] and r['period']<=3]
        self.assertTrue(any(r['support_messages'] for r in early))
        self.assertFalse(any(message['id'].startswith('MODEL_') for r in early for message in r['support_messages']))
        self.assertTrue(any(r['support_messages'] for r in records if not r['is_bot'] and r['period']>=4))
        reopened=Experiment(self.path)
        self.assertEqual(reopened.view(code,token)['phase'],'followup_games_finished')

    def test_history_methods_have_distinct_boundaries(self):
        history=[{'executed_choice':v} for v in [1,1,1,1,0]]
        self.assertEqual(support.history_trend({'method':'rate'},history)[0],'投資傾向')
        self.assertIsNone(support.history_trend({'method':'streak','length':3},history)[0])
        self.assertEqual(support.history_trend({'method':'streak','length':3},history[:-1])[0],'投資傾向')
        self.assertIsNone(support.history_trend({'method':'rate'},[{'executed_choice':1},{'executed_choice':0}])[0])


if __name__=='__main__':unittest.main(verbosity=2)
