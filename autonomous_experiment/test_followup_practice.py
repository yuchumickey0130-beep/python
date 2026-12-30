"""Realistic synthetic practice -> manual main start -> three games, for both uses."""
import copy,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from engine import Experiment
from followup import COLLECTION_STUDY,PRACTICE_REVISION
from runtime_config import read_support_rules
from test_followup import bundle,settings
from streamlit_bridge import dispatch_message
from webapp import ExperimentApp


class FollowupPracticeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'synthetic.sqlite3'
        self.e=Experiment(self.path,profile_bundle=bundle(),support_rules=read_support_rules())
        self.e.create_collection_study({'NEW1':False,'NEW2':True},now=0)
        self.e.create_followup_study(now=0)
        with self.e.study('support-20270115') as (_,c):c['external_surveys_enabled']=False
    def tearDown(self):self.tmp.cleanup()
    def login(self,kind,fine=False):
        code=self.e.create_protocol_entry(kind,fine if kind=='collection' else None,now=0)['entry_code']
        login=self.e.start_protocol(code,('NEW2' if fine else 'NEW1') if kind=='collection' else 'QA00',now=0)
        self.code,self.token=login['code'],login['token']
        if kind=='support':
            self.e.save_setup(self.code,self.token,'primary',dict(settings=settings()),now=0)
            self.e.save_setup(self.code,self.token,'profile',dict(traits={'N':'合う'},secondary={'key':'なし'}),now=0)
        return self.e.view(self.code,self.token,now=0)
    def turn(self,stage,game,turn,now):
        v=self.e.view(self.code,self.token,now=now)
        self.assertEqual((v['phase'],v['stage'],v['game'],v['turn']),('decision',stage,game,turn))
        if v['study_kind']=='support':
            self.e.tentative(self.code,self.token,game,turn,stage,1,1,now=now+1)
            feedback=self.e.view(self.code,self.token,now=now+1)['support_messages']
            if stage=='practice':
                self.assertTrue(feedback,'practice must show advice before main turn four')
                self.assertFalse(any(m['id'].startswith('MODEL_') for m in feedback))
        self.e.submit(self.code,self.token,game,turn,stage,1,2,now=now+2)
        result=self.e.view(self.code,self.token,now=now+2)
        self.assertEqual(result['phase'],'result');self.assertIn('num_invested',result['result'])
        self.e.confirm_result(self.code,self.token,game,turn,stage,1,now=now+3)
        return now+3
    def complete(self,kind,fine=False):
        initial=self.login(kind,fine)
        self.assertEqual((initial['phase'],initial['stage'],initial['game'],initial['practice_turns']),('practice_ready','practice',0,3))
        self.assertEqual(initial['practice_revision'],PRACTICE_REVISION)
        self.e.tick(now=500)
        self.assertEqual(self.e.view(self.code,self.token)['phase'],'practice_ready')
        self.e.begin_followup_stage(self.code,self.token,'practice',now=0)
        now=0
        for turn in range(1,4):now=self.turn('practice',0,turn,now)
        v=self.e.view(self.code,self.token,now=now)
        self.assertEqual(v['phase'],'practice_finished');self.assertIsNone(v['deadline']);self.assertIsNone(v['game_summary'])
        self.assertFalse(v['external_surveys']['post_game_url']);self.assertFalse(v['support_review'])
        self.e.interrupt_running_after_restart();self.e.tick(now=now+1000)
        again=Experiment(self.path)
        self.assertEqual(again.view(self.code,self.token)['phase'],'practice_finished')
        again.begin_followup_stage(self.code,self.token,'main',now=now)
        self.e=again
        main=self.e.view(self.code,self.token,now=now)
        self.assertEqual((main['stage'],main['game'],main['turn'],main['wealth'],main['published_distribution']),('main',1,1,500,None))
        with self.e.transaction(self.code) as (db,s):
            self.assertEqual(self.e.game_histories(db,s),{})
            self.assertTrue(all(p['streak']==0 for p in s['players']))
        turns=16 if kind=='collection' else 11
        for game in range(1,4):
            for turn in range(1,turns+1):now=self.turn('main',game,turn,now)
            self.assertEqual(self.e.view(self.code,self.token)['phase'],'game_summary')
            self.e.leave_game_summary(self.code,self.token,game,now=now)
            if game<3:self.e.ready(self.code,self.token,now=now)
        rows=self.e.records(self.e.sessions()[0]['id']);practice=[r for r in rows if r['stage']=='practice'];main=[r for r in rows if r['stage']=='main']
        self.assertEqual((len(practice),len(main)),(24,turns*3*8))
        self.assertFalse(any('hypothetical_settlement' in r for r in practice))
        for final in (r for r in main if r['period']==turns):
            expected=sum(r['executed_choice']==1 for r in main if (r['game'],r['player_id'])==(final['game'],final['player_id']))
            self.assertEqual(final['game_investment_count'],expected)
            if not final['is_bot']:self.assertEqual(expected,turns)
        self.assertEqual(self.e.view(self.code,self.token)['phase'],'followup_games_finished')
        return rows
    def test_collection_no_fine_three_practice_and_48_main_judgments(self):self.complete('collection')
    def test_collection_fine_uses_only_main_investments(self):self.complete('collection',True)
    def test_support_can_try_advice_in_practice_before_33_main_judgments(self):self.complete('support')
    def test_start_api_auth_sequence_and_duplicate_requests(self):
        self.login('collection');app=ExperimentApp(self.e,'synthetic-password')
        def post(step,token=None):return dispatch_message(app,dict(id='qa',path='/api/followup/begin',token=token or self.token,data=dict(code=self.code,step=step)))
        self.assertEqual(post('practice','wrong')['status'],403)
        self.assertEqual(post('main')['status'],400)
        self.assertEqual(post('unknown')['status'],400)
        with patch('followup.time.time',return_value=0):first=post('practice');second=post('practice')
        self.assertEqual(first['body']['state']['phase'],'decision');self.assertEqual(second['status'],200)
        self.assertNotIn('bot_pool',first['body']['state'])
        with self.e.connection() as db:self.assertEqual(db.execute("select count(*) from events where kind='participant_started_practice'").fetchone()[0],1)
    def test_existing_participant_is_not_rewound_to_practice(self):
        self.login('collection');self.e.begin_followup_stage(self.code,self.token,'practice',now=0)
        for turn in range(1,4):self.turn('practice',0,turn,(turn-1)*3)
        self.e.begin_followup_stage(self.code,self.token,'main',now=10)
        self.turn('main',1,1,10)
        before=self.e.records(self.e.sessions()[0]['id'])
        again=self.e.start_common_followup('NEW1',True,now=14)
        v=self.e.view(again['code'],again['token'])
        self.assertEqual((v['stage'],v['game'],v['turn']),('main',1,2))
        self.assertEqual(before,self.e.records(self.e.sessions()[0]['id']))


if __name__=='__main__':unittest.main()
