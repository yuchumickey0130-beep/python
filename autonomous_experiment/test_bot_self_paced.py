"""Participant-led Bot timing; synthetic sessions only, no real database."""
import concurrent.futures
import tempfile
import unittest
from pathlib import Path
from engine import Experiment
from webapp import ExperimentApp
from streamlit_bridge import dispatch_message


class SelfPacedTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory()
        self.engine=Experiment(Path(self.folder.name)/'synthetic.sqlite3')

    def tearDown(self):
        self.folder.cleanup()

    def room(self):
        code=self.engine.create('bot',now=0)
        token=self.engine.join(code,'QA')
        self.engine.ready(code,token,now=0)
        return code,token

    def records(self):
        return self.engine.records(self.engine.sessions()[0]['id'])

    def test_new_bot_default_and_human_default_are_separate(self):
        code,token=self.room()
        view=self.engine.view(code,token)
        self.assertEqual((view['decision_progression'],view['deadline']),('confirmed',20))
        self.assertEqual(view['durations'],dict(decision=20,result=15,rest=120))
        human=self.engine.create('human',now=0)
        state=next(x for x in self.engine.sessions() if x['code']==human)
        self.assertEqual((state['decision_progression'],state['durations']['decision']),('deadline',20))
        with self.assertRaises(ValueError):
            self.engine.create('human',timing_profile='bot_self_paced')

    def test_tentative_change_then_confirm_advances_and_separates_times(self):
        code,token=self.room()
        self.assertTrue(self.engine.tentative(code,token,0,1,'practice',1,3,now=3))
        view=self.engine.view(code,token)
        self.assertEqual((view['phase'],view['tentative_choice']),('decision',1))
        self.assertIsNone(view['result'])
        self.assertEqual(self.records(),[])
        self.engine.tentative(code,token,0,1,'practice',0,5,now=5)
        self.assertTrue(self.engine.submit(code,token,0,1,'practice',0,8,now=8))
        view=self.engine.view(code,token)
        self.assertEqual((view['phase'],view['deadline']),('result',23))
        own=next(x for x in self.records() if not x['is_bot'])
        self.assertEqual((own['initial_choice'],own['executed_choice']),(1,0))
        self.assertEqual((own['response_time'],own['final_choice_time']),(3,8))
        self.assertEqual(own['finalization_source'],'final_confirmation')
        self.engine.confirm_result(code,token,0,1,'practice',2,now=10)
        self.engine.tick(now=22.99)
        self.assertEqual(self.engine.view(code,token)['phase'],'result')
        self.engine.tick(now=23)
        view=self.engine.view(code,token)
        self.assertEqual((view['phase'],view['turn'],view['deadline']),('decision',2,43))
        self.assertIsNone(view['tentative_choice'])

    def test_explicit_twenty_seconds_is_confirmed_and_saved_sixty_seconds_stays_sixty(self):
        old=self.engine.create('bot',timing_profile='bot_self_paced',now=0)
        old_token=self.engine.join(old,'QA-OLD');self.engine.ready(old,old_token,now=0)
        code=self.engine.create('bot',timing_profile='pilot20',now=0)
        token=self.engine.join(code,'QA-NEW');self.engine.ready(code,token,now=0)
        view=self.engine.view(code,token,now=0)
        self.assertEqual((view['decision_progression'],view['durations']['decision']),('confirmed',20))
        reopened=Experiment(self.engine.path)
        self.assertEqual(reopened.view(old,old_token,now=0)['deadline'],60)
        with self.assertRaises(ValueError):self.engine.create('human',timing_profile='bot_collection20')

    def test_deadline_adopts_last_tentative_as_a_voluntary_choice(self):
        code,token=self.room()
        self.engine.tentative(code,token,0,1,'practice',0,2,now=2)
        self.engine.tentative(code,token,0,1,'practice',1,19,now=19)
        self.engine.tick(now=20)
        own=next(x for x in self.records() if not x['is_bot'])
        self.assertEqual((own['initial_choice'],own['executed_choice']),(0,1))
        self.assertEqual((own['choice_source'],own['response_time']),('participant',2))
        self.assertEqual(own['finalization_source'],'deadline_tentative')
        self.assertIsNone(own['final_choice_time'])

    def test_unselected_deadline_still_records_timeout(self):
        code,token=self.room()
        self.engine.tick(now=20)
        own=next(x for x in self.records() if not x['is_bot'])
        self.assertEqual((own['executed_choice'],own['choice_source']),(0,'timeout'))
        self.assertIsNone(own['intent_choice'])
        self.assertIsNone(own['response_time'])

    def test_invalid_or_stale_actions_do_not_change_tentative(self):
        code,token=self.room()
        with self.assertRaises(ValueError):self.engine.submit(code,token,0,1,'practice',1,2,now=2)
        self.engine.tentative(code,token,0,1,'practice',1,3,now=3)
        with self.assertRaises(ValueError):self.engine.submit(code,token,0,1,'practice',0,4,now=4)
        with self.assertRaises(ValueError):self.engine.tentative(code,token,0,1,'practice',0,1,now=4)
        for value in [float('nan'),float('inf'),True,0,-1]:
            with self.assertRaises(ValueError):self.engine.tentative(code,token,0,1,'practice',1,value,now=5)
        self.assertFalse(self.engine.tentative(code,token,0,1,'practice',0,20,now=20))
        self.assertFalse(self.engine.submit(code,token,0,1,'practice',1,20,now=20))
        self.engine.tick(now=20)
        self.assertEqual(self.engine.view(code,token)['result']['executed_choice'],1)

    def test_duplicate_confirmation_has_exactly_one_result(self):
        code,token=self.room()
        self.engine.tentative(code,token,0,1,'practice',1,1,now=1)
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            results=list(pool.map(lambda _:self.engine.submit(code,token,0,1,'practice',1,2,now=2),range(8)))
        self.assertEqual(sum(results),1)
        self.assertEqual(len(self.records()),8)
        self.assertEqual(self.engine.view(code,token)['deadline'],17)

    def test_abort_and_restart_preserve_tentative_without_executing(self):
        for restart in [False,True]:
            code,token=self.room()
            self.engine.tentative(code,token,0,1,'practice',1,2,now=2)
            if restart:self.engine.interrupt_running_after_restart()
            else:self.engine.stop(code,token,now=3)
            sid=next(x['id'] for x in self.engine.sessions() if x['code']==code)
            own=next(x for x in self.engine.records(sid) if not x['is_bot'])
            self.assertEqual(own['intent_choice'],1)
            self.assertEqual(own['choice_source'],'participant_tentative')
            self.assertIsNone(own['executed_choice'])
            self.assertIsNone(own['wealth_after'])

    def test_legacy_session_without_progression_field_remains_deadline_driven(self):
        code,token=self.room()
        with self.engine.transaction(code) as (_,s):s.pop('decision_progression')
        self.engine.submit(code,token,0,1,'practice',0,2,now=2)
        self.assertEqual(self.engine.view(code,token)['phase'],'decision')
        self.engine.tick(now=20)
        self.assertEqual(self.engine.view(code,token)['deadline'],35)

    def test_new_api_defaults_and_tentative_transport_are_available(self):
        app=ExperimentApp(self.engine,'synthetic-test-password')
        def request(i,path,data=None,token=''):
            return dispatch_message(app,dict(id=str(i),path=path,data=data,token=token))
        auth=request(1,'/api/admin/login',{'password':'synthetic-test-password'})['body']['token']
        code=request(2,'/api/admin/create',{'mode':'bot'},auth)['body']['code']
        token=request(3,'/api/join',{'code':code,'participant_label':'QA'})['body']['token']
        request(4,'/api/ready',{'code':code},token)
        view=request(5,'/api/state?code='+code,token=token)['body']
        self.assertEqual(view['decision_progression'],'confirmed')
        self.assertEqual(view['durations']['decision'],20)
        # Engine-level synthetic timestamps keep this test independent of sleeps.
        with self.engine.transaction(code) as (_,s):s['phase_started']-=2
        response=request(6,'/api/tentative',dict(code=code,stage='practice',game=0,turn=1,choice=1,rt=1),token)
        self.assertEqual(response['status'],200)
        view=request(7,'/api/state?code='+code,token=token)['body']
        self.assertEqual(view['tentative_choice'],1)
        self.assertNotIn('choices',view)
        self.assertNotIn('players',view)

    def test_three_games_complete_with_confirmation_driven_turns(self):
        code,token=self.room()
        for _ in range(51):
            view=self.engine.view(code,token)
            self.assertEqual(view['phase'],'decision')
            start=view['deadline']-view['durations']['decision']
            self.engine.tentative(code,token,view['game'],view['turn'],view['stage'],1,1,now=start+1)
            self.engine.submit(code,token,view['game'],view['turn'],view['stage'],1,3,now=start+3)
            result=self.engine.view(code,token)
            self.engine.tick(now=result['deadline'])
            view=self.engine.view(code,token)
            if view['phase'] in ('ready','break'):
                self.engine.ready(code,token,now=view['deadline'] or result['deadline'])
        self.assertEqual(self.engine.view(code,token)['phase'],'finished')
        self.assertEqual(len(self.records()),408)
        self.assertTrue(all(x['decision_progression']=='confirmed' for x in self.records()))


if __name__=='__main__':unittest.main(verbosity=2)
