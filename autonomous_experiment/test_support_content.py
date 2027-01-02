"""Old frozen wording must not silently suppress current common support."""
import copy,json,tempfile,unittest
from pathlib import Path
from engine import Experiment
from runtime_config import read_support_rules
from test_followup import bundle


class SupportContentMigrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.e=Experiment(Path(self.tmp.name)/'content.sqlite3',profile_bundle=bundle(),support_rules=read_support_rules())
        self.e.create_followup_study(now=0)
        self.r=self.e.start_common_followup('QA00',True,now=0)
        self.code,self.token=self.r['code'],self.r['token']
        self.settings=dict(goal='１位',budget=0,target=0,main=dict(key='直前人数',threshold=7,operator='以上',action='投資'),secondary={'key':'なし'})
        self.e.save_setup(self.code,self.token,'primary',dict(settings=self.settings),now=0)
        self.e.save_setup(self.code,self.token,'profile',dict(secondary=dict(key='直前成否',result='失敗',action='確認のみ')),now=0)
        self.e.begin_followup_stage(self.code,self.token,'practice',now=1)
    def tearDown(self):self.tmp.cleanup()
    def test_updates_pending_and_future_common_messages_without_changing_protocol_or_past_logs(self):
        self.e.tentative(self.code,self.token,0,1,'practice',1,1,now=2)
        self.e.submit(self.code,self.token,0,1,'practice',1,2,now=3)
        self.e.confirm_result(self.code,self.token,0,1,'practice',1,now=4)
        with self.e.transaction(self.code) as (db,s):
            sid=s['id'];p=next(p for p in s['players'] if not p['bot'])
            last=json.loads(db.execute('SELECT record FROM logs WHERE session_id=? AND player_id=? ORDER BY turn DESC',(sid,p['id'])).fetchone()[0])
            s['support_settings']['secondary']['result']='成功' if last['result']=='Success' else '失敗'
            s['rules']['version']='legacy-frozen-content'
            s['rules']['settings']['結果確認時間の通知']='いいえ'
            s['rules']['settings']['短時間の継続を通知']='いいえ'
            s['rules']['scenes']=[r for r in s['rules']['scenes'] if not r['id'].endswith('_INFO') and not r['id'].startswith('RANK_')]
            for scene in s['rules']['scenes']:
                if scene['id'].startswith('MODEL_'):scene['text']='frozen-model-text'
            old=copy.deepcopy(s)
        self.e.tentative(self.code,self.token,0,2,'practice',0,1,now=5)
        before=self.e.records(sid)
        self.assertFalse(any(m['group']=='goal' for m in self.e.view(self.code,self.token,now=5)['support_messages']))
        self.assertEqual(self.e.install_support_content_revision(now=6),1)
        view=self.e.view(self.code,self.token,now=6)
        self.assertTrue(any(m['group']=='goal' for m in view['support_messages']))
        self.assertTrue(any(m['id']=='C_SUB_INFO' for m in view['support_messages']))
        self.assertEqual(self.e.records(sid),before)
        with self.e.transaction(self.code) as (_,s):
            for field in ('main_turns','public_gaps','durations','support_intensity_order','deadline','choices'):
                if field!='choices':self.assertEqual(s[field],old[field])
            self.assertTrue(all(r['text']=='frozen-model-text' for r in s['rules']['scenes'] if r['id'].startswith('MODEL_')))
            self.assertEqual(s['rules']['settings']['結果確認時間の通知'],'はい')
            self.assertEqual(s['rules']['settings']['短時間の継続を通知'],'はい')
            self.assertTrue(any(r['id']=='TIME_CT_SHORT' for r in s['rules']['scenes']))
            pending=s['tentative_choices'][next(p['id'] for p in s['players'] if not p['bot'])]
            self.assertEqual(pending['choice'],0);self.assertEqual(pending['first_rt'],1)
            self.assertIn('+content-',s['rules']['version'])
        self.assertEqual(self.e.install_support_content_revision(now=7),0)

    def test_terminal_sessions_are_not_rewritten(self):
        with self.e.transaction(self.code) as (_,s):
            s.update(phase='followup_games_finished',deadline=None)
            s['rules']['version']='completed-old-content';s['rules']['scenes']=[]
        self.assertEqual(self.e.install_support_content_revision(now=6),0)
        with self.e.transaction(self.code) as (_,s):self.assertEqual(s['rules']['version'],'completed-old-content')


if __name__=='__main__':unittest.main()
