"""Secrets stay server-side; the Streamlit bridge keeps the same API permissions."""
import tempfile,unittest
from pathlib import Path
from engine import Experiment
from webapp import ExperimentApp
from streamlit_bridge import dispatch_message


class StreamlitBridgeTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory();self.engine=Experiment(Path(self.folder.name)/'test.sqlite3')
        self.app=ExperimentApp(self.engine,'synthetic-only-password');self.i=0
    def tearDown(self):self.folder.cleanup()
    def request(self,path,data=None,token=''):
        self.i+=1;return dispatch_message(self.app,dict(id=str(self.i),path=path,data=data,token=token))

    def test_admin_requires_password_for_export_and_logout_revokes_access(self):
        self.assertEqual(self.request('/api/admin/sessions')['status'],403)
        self.assertEqual(self.request('/api/admin/login',{'password':'wrong'})['status'],403)
        token=self.request('/api/admin/login',{'password':'synthetic-only-password'})['body']['token']
        code=self.request('/api/admin/create',{'mode':'bot','timing_profile':'quick'},token)['body']['code']
        participant=self.request('/api/join',{'code':code,'participant_label':'QA'})['body']['token']
        self.request('/api/ready',{'code':code},participant)
        state=self.request('/api/state?code='+code,token=participant)['body']
        self.assertEqual(state['durations']['decision'],5)
        self.engine.tick(now=state['deadline'])
        sid=self.engine.sessions()[0]['id']
        self.assertEqual(self.request('/api/admin/export?id='+sid,token=participant)['status'],403)
        exported=self.request('/api/admin/export?id='+sid,token=token)
        self.assertEqual(exported['status'],200);self.assertIn('decision_duration_seconds',exported['body'])
        self.assertNotIn('synthetic-only-password',exported['body'])
        self.request('/api/admin/logout',{},token)
        self.assertEqual(self.request('/api/admin/export?id='+sid,token=token)['status'],403)

    def test_bridge_cannot_fetch_files_or_another_service(self):
        for path in ['/engine.py','/../experiment.sqlite3','https://example.com/api/state','//example.com/api/state']:
            self.assertEqual(self.request(path)['status'],400)
        self.assertEqual(self.request('/api/unknown')['status'],404)
        self.assertEqual(self.request('/api/join',{'code':'x','large':'x'*9000})['status'],400)

    def test_mutation_returns_only_own_state_without_a_second_browser_request(self):
        code=self.engine.create('bot',timing_profile='quick',now=0)
        token=self.engine.join(code,'QA')
        response=self.request('/api/ready',dict(code=code),token)
        self.assertEqual(response['status'],200)
        state=response['body']['state']
        self.assertEqual(state['phase'],'decision')
        for private in ['players','participant_profile','bot_pool','seed','token_hash']:
            self.assertNotIn(private,state)
        self.assertIn('server_duration_ms',response)

    def test_malformed_requests_return_errors(self):
        for message in [None,{},dict(id=10,path='/api/state'),dict(id='1',path='/api/state',token=[])]:
            self.assertEqual(dispatch_message(self.app,message)['status'],400)

    def test_common_followup_entry_does_not_need_an_individual_link(self):
        from test_followup import bundle
        from runtime_config import read_support_rules
        self.engine=Experiment(Path(self.folder.name)/'support.sqlite3',profile_bundle=bundle(),support_rules=read_support_rules())
        self.app=ExperimentApp(self.engine,'synthetic-only-password')
        self.assertFalse(self.request('/api/followup/common/meta')['body']['enabled'])
        self.engine.create_followup_study()
        meta=self.request('/api/followup/common/meta')
        self.assertTrue(meta['body']['enabled'])
        self.assertEqual(self.request('/api/followup/common/start',{'participant_label':'Q','consent':True})['status'],400)
        data={'participant_label':'QA00','consent':True}
        first=self.request('/api/followup/common/start',data)
        self.assertEqual(first['status'],200)
        second=self.request('/api/followup/common/start',data)
        self.assertEqual(second['body']['code'],first['body']['code'])
        self.assertTrue(second['body']['resumed'])
        self.assertEqual(self.request('/api/admin/sessions',token=second['body']['token'])['status'],403)

    def test_common_login_throttles_failed_attempts_and_never_creates_unknown_people(self):
        from test_followup import bundle
        from runtime_config import read_support_rules
        self.engine=Experiment(Path(self.folder.name)/'support.sqlite3',profile_bundle=bundle(),support_rules=read_support_rules())
        self.engine.create_followup_study()
        self.app=ExperimentApp(self.engine,'synthetic-only-password')
        for _ in range(20):
            self.assertEqual(self.request('/api/followup/common/start',{'participant_label':'UNKNOWN','consent':True})['status'],400)
        self.assertEqual(self.request('/api/followup/common/start',{'participant_label':'UNKNOWN','consent':True})['status'],429)
        self.assertEqual(self.engine.sessions(),[])


if __name__=='__main__':unittest.main(verbosity=2)
