"""Editing boundaries and live goal changes with isolated synthetic participants."""
import copy
import tempfile
import unittest
from pathlib import Path
from engine import Experiment
from runtime_config import read_support_rules
from test_followup import bundle,settings
from webapp import ExperimentApp
from streamlit_bridge import dispatch_message
import support


class SupportEditingTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.engine=Experiment(Path(self.tmp.name)/'editing.sqlite3',profile_bundle=bundle(),support_rules=read_support_rules())
        self.engine.create_followup_study(now=0)
        with self.engine.study('support-20270115') as (_,c):c['external_surveys_enabled']=False
        result=self.engine.start_common_followup('QA00',True,now=0)
        self.code,self.token=result['code'],result['token']
        self.engine.save_setup(self.code,self.token,'primary',dict(settings=settings()),now=0)
        self.engine.save_setup(self.code,self.token,'profile',dict(secondary={'key':'なし'}),now=0)
    def tearDown(self):self.tmp.cleanup()
    def view(self,now=0):return self.engine.view(self.code,self.token,now=now)
    def finish(self,choice=1):
        v=self.view();start=v['deadline']-v['durations']['decision']
        self.engine.tentative(self.code,self.token,v['game'],v['turn'],v['stage'],choice,2,now=start+2)
        self.engine.submit(self.code,self.token,v['game'],v['turn'],v['stage'],choice,3,now=start+3)
        self.engine.confirm_result(self.code,self.token,v['game'],v['turn'],v['stage'],1,now=start+4)
        return start+4
    def begin_main(self):
        self.engine.begin_followup_stage(self.code,self.token,'practice',now=0)
        for _ in range(3):now=self.finish()
        self.assertEqual(self.view()['phase'],'practice_finished')
        self.engine.begin_followup_stage(self.code,self.token,'main',now=now+1)

    def test_criteria_only_before_after_practice_and_between_games(self):
        changed=settings();changed['main']['threshold']=6
        self.assertTrue(self.view()['criteria_editable'])
        self.engine.update_support_settings(self.code,self.token,changed,now=0)
        self.engine.begin_followup_stage(self.code,self.token,'practice',now=1)
        for _ in range(3):now=self.finish()
        self.engine.update_support_settings(self.code,self.token,settings(),now=now)
        self.engine.begin_followup_stage(self.code,self.token,'main',now=now+1)
        for _ in range(12):now=self.finish()
        self.assertEqual(self.view()['phase'],'game_summary')
        self.engine.update_support_settings(self.code,self.token,changed,now=now)
        self.engine.leave_game_summary(self.code,self.token,1,now=now+1)
        self.assertTrue(self.view()['criteria_editable'])
        self.engine.ready(self.code,self.token,now=now+2)
        v=self.view();self.assertEqual((v['phase'],v['game']),('decision',2))
        self.assertFalse(v['criteria_editable']);self.assertEqual(v['support_settings']['main']['threshold'],6)

    def test_goal_refresh_preserves_choice_rt_deadline_and_finalized_records(self):
        self.begin_main()
        for _ in range(3):self.finish()
        v=self.view();now=v['deadline']-60
        # Goal changes are available even before the first tentative choice.
        self.engine.update_support_goal(self.code,self.token,dict(goal='最大罰金',budget=600),now=now+1)
        self.engine.tentative(self.code,self.token,1,4,'main',1,2,now=now+2)
        with self.engine.transaction(self.code) as (_,s):
            p=self.engine.player(s,self.token);before=copy.deepcopy(s['tentative_choices'][p['id']]);deadline=s['deadline']
        self.engine.update_support_goal(self.code,self.token,dict(goal='最大罰金',budget=0),now=now+3)
        with self.engine.transaction(self.code) as (_,s):
            after=s['tentative_choices'][p['id']]
            for key in ('choice','first_choice','first_rt','last_rt','received'):self.assertEqual(after[key],before[key])
            self.assertEqual(s['deadline'],deadline)
            self.assertNotEqual(after['messages'],before['messages'])
            self.assertIn('BUDGET_OLD_OVER',{m['id'] for m in after['messages']})
        with self.assertRaises(ValueError):self.engine.update_support_goal(self.code,self.token,dict(goal='１位',main={'key':'なし'}),now=now+4)
        self.engine.submit(self.code,self.token,1,4,'main',1,5,now=now+5)
        sid=self.engine.sessions()[0]['id'];records=copy.deepcopy(self.engine.records(sid))
        self.engine.update_support_goal(self.code,self.token,dict(goal='１位'),now=now+6)
        self.assertEqual(self.engine.records(sid),records)
        with self.assertRaises(ValueError):self.engine.update_support_settings(self.code,self.token,settings(),now=now+6)

    def test_goals_cannot_change_an_expired_decision_or_enable_a_no_fine_budget(self):
        self.begin_main();v=self.view()
        with self.assertRaises(ValueError):self.engine.update_support_goal(self.code,self.token,dict(goal='１位'),now=v['deadline'])
        with self.engine.transaction(self.code) as (_,s):s['fine_enabled']=False
        with self.assertRaises(ValueError):self.engine.update_support_goal(self.code,self.token,dict(goal='最大罰金',budget=0),now=v['deadline']-59)

    def test_goal_does_not_erase_a_legacy_pending_criterion_change(self):
        self.begin_main()
        with self.engine.transaction(self.code) as (_,s):
            pending=settings();pending['main']['threshold']=7;s['pending_support_settings']=pending
        self.engine.update_support_goal(self.code,self.token,dict(goal='１位'),now=self.view()['deadline']-59)
        self.finish()
        v=self.view();self.assertEqual(v['support_settings']['goal'],'１位')
        self.assertEqual(v['support_settings']['main']['threshold'],7)

    def test_bridge_returns_updated_goal_and_edit_permissions_without_private_models(self):
        self.begin_main()
        app=ExperimentApp(self.engine,'synthetic-only')
        message=dict(id='goal-edit',path='/api/followup/goal',token=self.token,
                     data=dict(code=self.code,goal=dict(goal='１位')))
        # The bridge uses wall time: make this isolated decision current first.
        import time
        with self.engine.transaction(self.code) as (_,s):
            s.update(phase_started=time.time(),deadline=time.time()+60,last_seen=time.time())
        response=dispatch_message(app,message)
        self.assertEqual(response['status'],200)
        v=response['body']['state'];self.assertEqual(v['support_settings']['goal'],'１位')
        self.assertTrue(v['goal_editable']);self.assertFalse(v['criteria_editable'])
        self.assertNotIn('participant_profile',v)

    def test_rank_sentence_keeps_numeric_condition_direction(self):
        c=dict(key='公開順位',threshold=5,operator='以上',action='投資')
        self.assertEqual(support.describe(c),'公開時点の順位が5位以下（下位側）なら、投資する')
        self.assertTrue(support.condition(c,dict(bounds=dict(rank=(6,6),gap=(0,0)))))
        self.assertFalse(support.condition(c,dict(bounds=dict(rank=(4,4),gap=(0,0)))))
        c.update(operator='以下',threshold=4)
        self.assertIn('4位以上（上位側）',support.describe(c))


if __name__=='__main__':unittest.main(verbosity=2)
