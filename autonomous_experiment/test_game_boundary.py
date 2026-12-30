"""Synthetic regression tests for final-turn counts and untimed game boundaries."""
import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from engine import Experiment
from followup import COLLECTION_STUDY,GAME_FLOW_REVISION
from runtime_config import read_support_rules
from streamlit_bridge import dispatch_message
from webapp import ExperimentApp
from test_followup import bundle


class GameBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'synthetic.sqlite3'
        self.engine=Experiment(self.path,profile_bundle=bundle(),support_rules=read_support_rules())
        self.engine.create_collection_study({'QA50':False},now=0)
        with self.engine.study(COLLECTION_STUDY) as (_,c):c['practice_turns']=0  # Existing saved game.
        login=self.engine.start_common_followup('QA50',True,now=0)
        self.code=login['code'];self.token=login['token']
        self.engine.save_setup(self.code,self.token,'collection',{},now=0)
    def tearDown(self):self.tmp.cleanup()
    def final_result(self):
        now=0
        for turn in range(1,17):
            self.engine.submit(self.code,self.token,1,turn,'main',turn%2,2,now=now+2)
            if turn<16:self.engine.confirm_result(self.code,self.token,1,turn,'main',1,now=now+3)
            else:return now+2
            now+=3
    def test_last_result_retains_counts_then_summary_and_break_survive_restarts(self):
        now=self.final_result();v=self.engine.view(self.code,self.token,now=now)
        self.assertEqual(v['phase'],'result')
        self.assertEqual(v['result']['num_invested']+v['result']['num_not_invested'],8)
        self.assertEqual(v['result']['num_success']+v['result']['num_failed'],v['result']['num_invested'])
        self.engine.confirm_result(self.code,self.token,1,16,'main',2,now=now+2)
        summary=self.engine.view(self.code,self.token,now=now+2)
        self.assertEqual(summary['phase'],'game_summary');self.assertIsNone(summary['deadline'])
        self.assertIsNone(summary['result'])
        rows=self.engine.records(self.engine.sessions()[0]['id'])
        self.engine.interrupt_running_after_restart()
        reopened=Experiment(self.path)
        reopened.tick(now=now+10000)
        self.assertEqual(reopened.view(self.code,self.token)['phase'],'game_summary')
        with self.assertRaises(ValueError):reopened.confirm_result(self.code,self.token,1,16,'main',1,now=now+100)
        reopened.leave_game_summary(self.code,self.token,1,now=now+100)
        reopened.interrupt_running_after_restart();reopened.tick(now=now+10000)
        self.assertEqual(reopened.view(self.code,self.token)['phase'],'break')
        self.assertEqual(rows,reopened.records(reopened.sessions()[0]['id']))
        reopened.ready(self.code,self.token,now=now+101)
        v=reopened.view(self.code,self.token,now=now+101)
        self.assertEqual((v['phase'],v['game'],v['turn'],v['wealth']),('decision',2,1,500))
    def test_timeout_of_last_result_also_opens_untimed_summary(self):
        now=self.final_result()
        self.engine.presence(self.code,self.token,now=now+25)
        self.engine.tick(now=now+30)
        self.assertEqual(self.engine.view(self.code,self.token)['phase'],'game_summary')
        final=next(r for r in self.engine.records(self.engine.sessions()[0]['id']) if not r['is_bot'] and r['period']==16)
        self.assertIsNone(final['result_review_time'])
    def test_next_endpoint_auth_idempotency_and_private_state(self):
        now=self.final_result();self.engine.confirm_result(self.code,self.token,1,16,'main',1,now=now+1)
        app=ExperimentApp(self.engine,'synthetic-admin')
        def post(token,game):return dispatch_message(app,dict(id='qa',path='/api/game-summary/next',token=token,data=dict(code=self.code,game=game)))
        self.assertEqual(post('wrong',1)['status'],403)
        self.assertEqual(post(self.token,2)['status'],400)
        with patch('followup.time.time',return_value=now+2):response=post(self.token,1)
        self.assertEqual(response['status'],200)
        self.assertEqual(response['body']['state']['phase'],'break')
        for key in ['players','bot_pool','participant_profile','seed']:self.assertNotIn(key,response['body']['state'])
        self.assertEqual(post(self.token,1)['status'],200)
        with self.engine.connection() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM events WHERE kind='game_summary_next'").fetchone()[0],1)
    def test_existing_second_game_setup_migrates_without_resetting_logs(self):
        now=self.final_result()
        with self.engine.transaction(self.code) as (_,s):
            s.update(phase='collection_setup',deadline=None,game=2,manual_game_summary=False)
            s.pop('game_flow_revision',None);s['durations']['rest']=120
        before=self.engine.records(self.engine.sessions()[0]['id'])
        login=self.engine.start_common_followup('QA50',True,now=now+3)
        self.token=login['token'];v=self.engine.view(self.code,self.token)
        self.assertEqual((v['phase'],v['game'],v['turn']),('collection_setup',2,16))
        self.assertEqual(v['game_flow_revision'],GAME_FLOW_REVISION);self.assertEqual(v['durations']['rest'],0)
        self.assertEqual(before,self.engine.records(self.engine.sessions()[0]['id']))
        self.engine.save_setup(self.code,self.token,'collection',{},now=now+4)
        self.assertEqual(self.engine.view(self.code,self.token)['turn'],1)


if __name__=='__main__':unittest.main()
