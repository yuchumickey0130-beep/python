"""Synthetic reset keeps observations while renewing enrolment and credentials."""
import copy,json,tempfile,unittest
from pathlib import Path
from engine import Experiment
from followup import COMMON_STUDY,COMMON_TEST_STUDY
from test_followup import bundle,settings
from runtime_config import read_support_rules
from streamlit_bridge import dispatch_message
from webapp import ExperimentApp


class TestRunResetTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.e=Experiment(Path(self.tmp.name)/'reset.sqlite3',profile_bundle=bundle(),support_rules=read_support_rules())
        self.e.create_followup_study(now=0)
        with self.e.study(COMMON_STUDY) as (_,c):test=copy.deepcopy(c)
        test.update(id=COMMON_TEST_STUDY,version='SYNTHETIC-support')
        test['bundle']['profiles'][0]['id']='TEST';test['bundle']['aliases']={'TEST':'TEST'}
        with self.e.connection() as db:db.execute('INSERT INTO followup_studies(id,created,config) VALUES(?,?,?)',(COMMON_TEST_STUDY,0,json.dumps(test)))
        self.entry=self.e.create_protocol_entry('support',is_test=True,now=0)['entry_code']
        self.r=self.e.start_protocol(self.entry,'TEST',now=0)
    def tearDown(self):self.tmp.cleanup()
    def play_one(self):
        r=self.r
        self.e.save_setup(r['code'],r['token'],'primary',dict(settings=settings()),now=0)
        self.e.save_setup(r['code'],r['token'],'profile',dict(secondary={'key':'なし'}),now=0)
        self.e.begin_followup_stage(r['code'],r['token'],'practice',now=1)
        self.e.tentative(r['code'],r['token'],0,1,'practice',1,2,now=3)
        self.e.submit(r['code'],r['token'],0,1,'practice',1,3,now=4)
    def test_reset_of_active_trial_preserves_logs_and_returns_fresh_initial_settings(self):
        self.play_one();sid=next(s['id'] for s in self.e.sessions() if s['code']==self.r['code']);before=self.e.records(sid)
        new=self.e.reset_test_session(self.r['code'],self.r['token'],now=5)
        self.assertNotEqual(new['code'],self.r['code']);self.assertNotEqual(new['token'],self.r['token'])
        self.assertEqual(self.e.records(sid),before)
        v=self.e.view(new['code'],new['token'],now=5)
        self.assertEqual((v['phase'],v['stage'],v['game'],v['turn']),('setup_primary','practice',0,1))
        self.assertEqual((v['main_turns'],v['practice_turns']),(12,3));self.assertEqual(v['support_settings']['main']['key'],'なし')
        self.assertEqual(new['entry_code'],self.entry);self.assertTrue(v['is_test'])
        with self.assertRaises(PermissionError):self.e.view(self.r['code'],self.r['token'],now=5)
        again=self.e.start_protocol(self.entry,'TEST',now=6);self.assertEqual(again['code'],new['code'])
    def test_reset_after_abort_and_repeat_reset_need_no_new_code_or_id(self):
        self.e.stop(self.r['code'],token=self.r['token'])
        new=self.e.reset_test_session(self.r['code'],self.r['token'],now=5)
        next_run=self.e.reset_test_session(new['code'],new['token'],now=6)
        self.assertEqual(next_run['entry_code'],self.entry)
        self.assertEqual(len(self.e.sessions()),3)
        with self.e.connection() as db:
            rows=db.execute('SELECT person_id FROM followup_enrolments WHERE study_id=?',(COMMON_TEST_STUDY,)).fetchall()
        self.assertEqual(sum(r['person_id']=='TEST' for r in rows),1)
        self.assertEqual(sum(r['person_id'].startswith('archived-test:') for r in rows),2)
    def test_production_and_wrong_credentials_are_rejected(self):
        real=self.e.start_common_followup('QA01',True,now=0)
        with self.assertRaises(PermissionError):self.e.reset_test_session(real['code'],real['token'],now=1)
        with self.assertRaises(PermissionError):self.e.reset_test_session(self.r['code'],real['token'],now=1)
        self.assertEqual(len(self.e.sessions()),2)
    def test_bridge_response_contains_fresh_authenticated_state(self):
        app=ExperimentApp(self.e,'synthetic-reset-only')
        response=dispatch_message(app,dict(id='reset-synthetic-1',path='/api/followup/test-reset',token=self.r['token'],data={'code':self.r['code']}))
        self.assertEqual(response['status'],200)
        self.assertEqual(response['body']['state']['phase'],'setup_primary')
        self.assertTrue(response['body']['state']['is_test'])
        self.assertNotEqual(response['body']['code'],self.r['code'])


if __name__=='__main__':unittest.main()
