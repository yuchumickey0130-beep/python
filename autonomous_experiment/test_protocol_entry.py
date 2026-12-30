"""Independent researcher-created codes; synthetic profiles only."""
import copy,json,tempfile,unittest
from pathlib import Path
from engine import Experiment
from followup import COMMON_STUDY,COMMON_TEST_STUDY,COLLECTION_STUDY,COLLECTION_TEST_STUDY
from runtime_config import read_support_rules
from test_followup import bundle


class ProtocolEntryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.e=Experiment(Path(self.tmp.name)/'qa.sqlite3',profile_bundle=bundle(),support_rules=read_support_rules())
        self.e.create_followup_study(now=0)
        self.e.create_collection_study({'NEW1':False,'NEW2':True},now=0)
        self.e.create_collection_study({'TESTDATA':True,'TESTDATA0':False},study_id=COLLECTION_TEST_STUDY,now=0)
        # Previously issued codes and already-started studies keep their flow.
        for study_id in (COMMON_STUDY,COLLECTION_STUDY,COLLECTION_TEST_STUDY):
            with self.e.study(study_id) as (_,c):c['practice_turns']=0
        with self.e.study(COMMON_STUDY) as (_,c):test=copy.deepcopy(c)
        test.update(id=COMMON_TEST_STUDY,version='SYNTHETIC-SUPPORT')
        test['bundle']['profiles'][0]['id']='TEST';test['bundle']['aliases']={'TEST':'TEST'}
        with self.e.connection() as db:db.execute('INSERT INTO followup_studies(id,created,config) VALUES(?,?,?)',(COMMON_TEST_STUDY,0,json.dumps(test)))
    def tearDown(self):self.tmp.cleanup()

    def test_codes_for_collection_and_support_are_active_simultaneously(self):
        data=self.e.create_protocol_entry('collection',False,now=0)
        support=self.e.create_protocol_entry('support',now=1)
        self.assertNotEqual(data['entry_code'],support['entry_code'])
        self.assertEqual(len(self.e.protocol_entries()),2)
        a=self.e.start_protocol(data['entry_code'],'NEW1',True,now=2)
        b=self.e.start_protocol(support['entry_code'],'QA00',True,now=2)
        av=self.e.view(a['code'],a['token'],now=2);bv=self.e.view(b['code'],b['token'],now=2)
        self.assertEqual((av['study_kind'],av['main_turns'],av['durations']['decision'],av['decision_progression']),('collection',16,30,'single'))
        self.assertEqual((bv['study_kind'],bv['main_turns'],bv['durations']['decision'],bv['decision_progression']),('support',11,60,'confirmed'))
        self.e.save_setup(a['code'],a['token'],'collection',{},now=2)
        self.assertTrue(self.e.submit(a['code'],a['token'],1,1,'main',1,2,now=4))
        self.assertFalse(self.e.submit(a['code'],a['token'],1,1,'main',0,3,now=5))
        self.assertEqual(self.e.view(a['code'],a['token'],now=4)['phase'],'result')
        self.assertEqual(self.e.view(b['code'],b['token'],now=4)['phase'],'setup_primary')
        self.assertEqual(len(self.e.records(next(s['id'] for s in self.e.sessions() if s['code']==a['code']))),8)

    def test_new_volunteers_register_with_assigned_condition_without_three_person_limit(self):
        code=self.e.create_protocol_entry('collection',False,now=0)['entry_code']
        for n in range(10):self.e.start_protocol(code,f'V{n:03}',True,now=1)
        self.assertEqual(len(self.e.sessions()),10)
        with self.e.study(COLLECTION_STUDY) as (_,c):self.assertEqual(len(c['participants']),12)
        for bad in ['TEST','QA00','S','bad space','TOOLONG']:
            with self.assertRaises(ValueError):self.e.start_protocol(code,bad,True,now=1)

    def test_condition_cannot_be_changed_by_switching_codes_or_overwriting_id(self):
        no=self.e.create_protocol_entry('collection',False,now=0)['entry_code']
        yes=self.e.create_protocol_entry('collection',True,now=0)['entry_code']
        r=self.e.start_protocol(no,'V123',True,now=1)
        with self.assertRaises(ValueError):self.e.start_protocol(yes,'V123',True,now=2)
        again=self.e.start_protocol(no,'v123',True,now=3)
        self.assertEqual(again['code'],r['code']);self.assertTrue(again['resumed'])
        outside=self.e.start_protocol(no,'W123',now=3)
        with self.e.transaction(outside['code']) as (_,s):
            self.assertEqual(s['consent'],dict(method='researcher_managed',confirmed_in_app=False))

    def test_support_requires_its_own_known_profile(self):
        code=self.e.create_protocol_entry('support',now=0)['entry_code']
        with self.assertRaises(ValueError):self.e.start_protocol(code,'V123',True,now=1)
        self.assertEqual(len(self.e.sessions()),0)

    def test_test_codes_use_separate_synthetic_studies(self):
        data=self.e.create_protocol_entry('collection',False,True,now=0)
        support=self.e.create_protocol_entry('support',is_test=True,now=0)
        a=self.e.start_protocol(data['entry_code'],'TESTDATA0',True,now=1)
        b=self.e.start_protocol(support['entry_code'],'TEST',True,now=1)
        self.assertEqual(a['study_id'],COLLECTION_TEST_STUDY)
        self.assertEqual(b['study_id'],COMMON_TEST_STUDY)
        self.assertTrue(all(s['is_test'] for s in self.e.sessions()))

    def test_existing_synthetic_collection_upgrades_future_control_not_prior_logs(self):
        r=self.e.start_common_followup('TESTDATA0',True,now=0)
        with self.e.transaction(r['code']) as (_,s):s['decision_progression']='confirmed'
        code=self.e.create_protocol_entry('collection',False,True,now=1)['entry_code']
        same=self.e.start_protocol(code,'TESTDATA0',True,now=2)
        self.assertEqual(r['code'],same['code'])
        with self.e.transaction(r['code']) as (_,s):
            self.assertEqual(s['decision_progression'],'single');self.assertEqual(len(s['control_changes']),1)

    def test_browser_bridge_checks_admin_and_joins_with_code_plus_id(self):
        from webapp import ExperimentApp
        from streamlit_bridge import dispatch_message
        app=ExperimentApp(self.e,'synthetic-password');number=0
        def call(path,data=None,token=''):
            nonlocal number
            number+=1;return dispatch_message(app,dict(id=str(number),path=path,data=data,token=token))
        self.assertEqual(call('/api/admin/protocol/entries')['status'],403)
        self.assertEqual(call('/api/admin/protocol/create',dict(kind='collection',fine_enabled=False))['status'],403)
        admin=call('/api/admin/login',dict(password='synthetic-password'))['body']['token']
        a=call('/api/admin/protocol/create',dict(kind='collection',fine_enabled=False),admin)
        b=call('/api/admin/protocol/create',dict(kind='support'),admin)
        self.assertEqual((a['status'],b['status']),(200,200))
        self.assertEqual(len(call('/api/admin/protocol/entries',token=admin)['body']),2)
        person=call('/api/protocol/start',dict(entry_code=a['body']['entry_code'],participant_label='V234'))
        self.assertEqual(person['status'],200)
        self.assertEqual(call('/api/admin/protocol/entries',token=person['body']['token'])['status'],403)

if __name__=='__main__':unittest.main()
