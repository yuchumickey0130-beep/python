"""Synthetic-only common-ID baseline acquisition, separate from support trials."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from engine import Experiment
from followup import COLLECTION_STUDY,COLLECTION_TEST_STUDY
from runtime_config import read_support_rules
from test_followup import bundle,settings


class CollectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.engine=Experiment(Path(self.tmp.name)/'qa.sqlite3',profile_bundle=bundle(),support_rules=read_support_rules())
        self.engine.create_followup_study(now=0)
        self.engine.create_collection_study({'NEW01':False,'NEW02':True},now=0)
        # Preserve regression coverage for pre-practice saved studies.
        with self.engine.study(COLLECTION_STUDY) as (_,c):c['practice_turns']=0

    def tearDown(self):self.tmp.cleanup()

    def start(self,label='NEW01'):
        r=self.engine.start_common_followup(label,True,now=0)
        return r['code'],r['token']

    def test_collection_has_no_model_support_setup_or_survey_gate(self):
        code,token=self.start()
        v=self.engine.view(code,token,now=0)
        self.assertEqual((v['study_kind'],v['phase'],v['main_turns']),('collection','collection_setup',16))
        self.assertEqual(v['durations'],dict(decision=30,result=30,rest=0))
        self.assertFalse(v['fine_enabled']);self.assertFalse(v['settings_editable'])
        self.assertFalse(v['external_surveys']['enabled'])
        self.assertEqual(v['trait_candidates'],[])
        with self.assertRaises(ValueError):self.engine.save_setup(code,token,'primary',dict(settings=settings()),now=0)
        with self.assertRaises(ValueError):self.engine.update_support_settings(code,token,settings(),now=0)
        self.engine.save_setup(code,token,'collection',{},now=0)
        self.assertEqual(v['decision_progression'],'single')
        with self.assertRaises(ValueError):self.engine.tentative(code,token,1,1,'main',1,1,now=1)
        v=self.engine.view(code,token,now=1)
        self.assertEqual(v['support_messages'],[])
        self.engine.submit(code,token,1,1,'main',1,2,now=2)
        self.assertEqual(self.engine.view(code,token,now=2)['phase'],'result')
        row=next(r for r in self.engine.records(self.engine.sessions()[0]['id']) if not r['is_bot'])
        self.assertEqual((row['study_kind'],row['human_opponents']),('collection','learned_bots'))
        self.assertIsNone(row['prediction_model']);self.assertIsNone(row['support_settings'])
        self.assertEqual((row['response_time'],row['final_choice_time']),(2,2))

    def test_full_three_games_records_48_human_judgments_and_reuses_progress(self):
        code,token=self.start('NEW02');now=0
        for game in range(1,4):
            v=self.engine.view(code,token,now=now)
            self.assertEqual(v['phase'],'collection_setup' if game==1 else 'decision')
            if game==1:self.engine.save_setup(code,token,'collection',{},now=now)
            for turn in range(1,17):
                self.engine.submit(code,token,game,turn,'main',turn%2,2,now=now+2)
                self.engine.confirm_result(code,token,game,turn,'main',1,now=now+3)
                now+=3
            v=self.engine.view(code,token,now=now)
            self.assertEqual(v['phase'],'game_summary')
            self.assertIsNone(v['deadline'])
            self.assertIsNotNone(v['game_summary'])
            self.engine.tick(now=now+1000)
            self.assertEqual(self.engine.view(code,token,now=now)['phase'],'game_summary')
            before=self.engine.records(self.engine.sessions()[0]['id'])
            self.engine.leave_game_summary(code,token,game,now=now)
            self.engine.leave_game_summary(code,token,game,now=now)
            self.assertEqual(before,self.engine.records(self.engine.sessions()[0]['id']))
            if game<3:
                self.assertEqual(self.engine.view(code,token,now=now)['phase'],'break')
                self.assertIsNone(self.engine.view(code,token,now=now)['deadline'])
                self.engine.ready(code,token,now=now)
                self.assertEqual(self.engine.view(code,token,now=now)['turn'],1)
                with self.assertRaises(ValueError):self.engine.leave_game_summary(code,token,game,now=now)
        self.assertEqual(self.engine.view(code,token,now=now)['phase'],'followup_games_finished')
        s=self.engine.sessions()[0];rows=self.engine.records(s['id'])
        self.assertEqual(len(rows),384)
        human=[r for r in rows if not r['is_bot']]
        self.assertEqual(len(human),48)
        self.assertTrue(all(r['condition']=='normal' and r['fine_enabled'] and not r['support_messages'] for r in human))
        self.assertTrue(all(r['main_turns']==16 and r['decision_duration_seconds']==30 for r in human))
        self.assertTrue(all(r['bot_model'] or r['bot_fixed_investment'] for r in rows if r['is_bot']))
        self.assertEqual(len(self.engine.followup_invitations('support-20270115')['invitations']),15)
        self.assertFalse(any(x['started'] for x in self.engine.followup_invitations('support-20270115')['invitations']))
        again=self.engine.start_common_followup('NEW02',True,now=now+1)
        self.assertEqual(again['code'],code);self.assertTrue(again['resumed'])
        self.assertEqual(self.engine.view(code,again['token'],now=now+1)['phase'],'followup_games_finished')

    def test_resume_keeps_opponents_before_single_choice(self):
        code,token=self.start();self.engine.save_setup(code,token,'collection',{},now=0)
        with self.engine.transaction(code) as (_,s):choices=copy.deepcopy(s['choices'])
        again=self.engine.start_common_followup('new01',True,now=3)
        v=self.engine.view(code,again['token'],now=3)
        self.assertEqual((v['phase'],v['tentative_choice']),('paused',None))
        self.engine.presence(code,again['token'],resume=True,now=100)
        with self.engine.transaction(code) as (_,s):self.assertEqual(s['choices'],choices)
        self.assertEqual(self.engine.view(code,again['token'],now=100)['deadline'],127)

    def test_registry_requires_assigned_full_id_consent_and_rejects_overwrite(self):
        for label in ('UNREGISTERED','NEW',''):
            with self.assertRaises(ValueError):self.engine.start_common_followup(label,True,now=0)
        with self.assertRaises(ValueError):self.engine.start_common_followup('NEW01',False,now=0)
        self.engine.create_collection_study({'NEW01':False,'NEW02':True},now=1)
        with self.assertRaises(ValueError):self.engine.create_collection_study({'NEW01':True},now=1)
        for bad in ({'QA00':False},{'bad space':True},{'TEST':False},{'OKAY':'no'}):
            with self.assertRaises(ValueError):self.engine.create_collection_study(bad,now=1)

    def test_result_confirmation_advances_immediately_and_deadline_still_caps_at_thirty(self):
        code,token=self.start();self.engine.save_setup(code,token,'collection',{},now=0)
        self.engine.submit(code,token,1,1,'main',1,2,now=2)
        self.assertEqual(self.engine.view(code,token,now=2)['deadline'],32)
        self.engine.confirm_result(code,token,1,1,'main',3,now=5)
        v=self.engine.view(code,token,now=5)
        self.assertEqual((v['phase'],v['turn'],v['deadline']),('decision',2,35))
        row=next(r for r in self.engine.records(self.engine.sessions()[0]['id']) if not r['is_bot'])
        self.assertEqual((row['result_review_time'],row['result_exit_source']),(3,'participant_confirmation'))
        self.engine.presence(code,token,now=25);self.engine.tick(now=35)
        v=self.engine.view(code,token,now=35)
        self.assertEqual((v['phase'],v['deadline']),('result',65))
        self.engine.presence(code,token,now=55);self.engine.tick(now=64.99)
        self.assertEqual(self.engine.view(code,token,now=64.99)['phase'],'result')
        self.engine.tick(now=65)
        self.assertEqual(self.engine.view(code,token,now=65)['turn'],3)

    def test_live_clock_starts_after_opponent_computation(self):
        from unittest.mock import patch
        code,token=self.start();clock=[100.]
        original=self.engine.followup_bot_choice
        def slow(db,s,p,history=None):
            clock[0]+=1
            return original(db,s,p,history)
        with self.engine.transaction(code) as (_,s):s['wall_clock_after_computation']=True
        with patch('engine.time.time',side_effect=lambda:clock[0]),patch.object(self.engine,'followup_bot_choice',side_effect=slow):
            self.engine.save_setup(code,token,'collection',{},now=100)
        self.assertEqual(self.engine.view(code,token,now=107)['deadline'],137)

    def test_timing_update_preserves_completed_records_and_uses_new_limits_after_resume(self):
        with self.engine.study(COLLECTION_STUDY) as (_,c):c['durations'].update(decision=20,result=15);c['result_progression']='deadline';c.pop('timing_revision',None)
        code,token=self.start();self.engine.save_setup(code,token,'collection',{},now=0)
        self.engine.submit(code,token,1,1,'main',1,2,now=2)
        self.engine.presence(code,token,pause=True,now=4)
        before=self.engine.records(self.engine.sessions()[0]['id'])
        with self.engine.study(COLLECTION_STUDY) as (_,c):c['durations'].update(decision=30,result=30);c['result_progression']='confirmed';c['timing_revision']='new-30s'
        again=self.engine.start_common_followup('NEW01',True,now=5)
        self.assertEqual(before,self.engine.records(self.engine.sessions()[0]['id']))
        self.engine.presence(code,again['token'],resume=True,now=10)
        v=self.engine.view(code,again['token'],now=10)
        self.assertEqual((v['durations']['result'],v['deadline']),(30,38))

    def test_test_collection_is_synthetic_and_separate(self):
        self.engine.create_collection_study({'TESTDATA':True,'TESTDATA0':False},study_id=COLLECTION_TEST_STUDY,now=0)
        r=self.engine.start_common_followup('TESTDATA0',True,now=0)
        v=self.engine.view(r['code'],r['token'],now=0)
        self.assertEqual(v['study_id'],COLLECTION_TEST_STUDY);self.assertTrue(v['is_test'])
        self.assertFalse(v['fine_enabled'])
        with self.engine.study(COLLECTION_STUDY) as (db,_):
            self.assertEqual(db.execute('SELECT count(*) FROM followup_enrolments WHERE study_id=?',(COLLECTION_STUDY,)).fetchone()[0],0)


if __name__=='__main__':unittest.main()
