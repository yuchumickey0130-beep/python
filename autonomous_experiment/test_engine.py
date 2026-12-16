import concurrent.futures
import csv
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
import urllib.request
import urllib.error

from engine import Experiment
from server import make_server


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.engine=Experiment(Path(self.tmp.name)/'experiment.sqlite3')

    def tearDown(self):
        self.tmp.cleanup()

    def bot_room(self, feedback=False):
        code=self.engine.create('bot',feedback,now=0,durations=dict(decision=15,result=15,rest=120))
        token=self.engine.join(code)
        self.engine.ready(code,token,now=0)
        return code,token

    def finish_turn(self, code, token, answer=True, rt=1.):
        s=self.engine.view(code,token,now=0)
        self.assertEqual(s['phase'],'decision')
        if answer:
            self.engine.submit(code,token,s['game'],s['turn'],s['stage'],0,rt,
                               now=s['deadline']-15+rt)
        self.engine.tick(now=s['deadline'])
        result=self.engine.view(code,token,now=0)
        self.engine.tick(now=result['deadline'])

    def enter_main(self, code, token):
        for _ in range(3): self.finish_turn(code,token)
        self.assertEqual(self.engine.view(code,token)['phase'],'ready')
        self.engine.ready(code,token,now=100)

    def test_complete_three_games_without_admin_and_persistent_export(self):
        code,token=self.bot_room()
        self.enter_main(code,token)
        for game in range(1,4):
            for _ in range(16): self.finish_turn(code,token)
            state=self.engine.view(code,token)
            if game<3:
                self.assertEqual(state['phase'],'break')
                self.engine.ready(code,token,now=state['deadline'])
        self.assertEqual(self.engine.view(code,token)['phase'],'finished')
        summary=self.engine.view(code,token)['game_summary']
        self.assertTrue(1<=summary['rank']<=8)
        self.assertAlmostEqual(summary['wealth'],500*1.1**16)
        sessions=self.engine.sessions(); sid=sessions[0]['id']
        self.assertEqual(sessions[0]['rows'],(3+48)*8)
        reopened=Experiment(self.engine.path)
        self.assertEqual(len(reopened.records(sid)),408)
        self.assertTrue(reopened.export_csv(sid).startswith(b'\xef\xbb\xbf'))
        self.engine.create('human')
        self.assertEqual(len(self.engine.records(sid)),408)
        # Participant API does not disclose bot seeds, choices or unrevealed wealth.
        view=self.engine.view(code,token)
        self.assertNotIn('seed',view)
        self.assertNotIn('players',view)
        self.assertNotIn('choices',view)

    def test_eight_people_start_only_after_everyone_ready(self):
        code=self.engine.create('human',now=0)
        tokens=[self.engine.join(code) for _ in range(8)]
        for token in tokens[:-1]: self.engine.ready(code,token,now=0)
        self.assertEqual(self.engine.view(code,tokens[0])['phase'],'lobby')
        self.engine.ready(code,tokens[-1],now=0)
        self.assertEqual(self.engine.view(code,tokens[0])['phase'],'decision')
        with self.assertRaises(ValueError): self.engine.join(code)

    def test_concurrent_submit_and_finalize_are_exactly_once(self):
        code,token=self.bot_room()
        def submit(_): return self.engine.submit(code,token,0,1,'practice',0,1,now=1)
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            accepted=list(pool.map(submit,range(8)))
        self.assertEqual(sum(accepted),1)
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(lambda _:self.engine.tick(now=15),range(8)))
        sid=self.engine.sessions()[0]['id']
        self.assertEqual(len(self.engine.records(sid)),8)
        self.assertEqual(self.engine.view(code,token)['wealth'],550)

    def test_timeout_is_not_voluntary_choice_and_restart_keeps_data(self):
        code,token=self.bot_room()
        self.engine.tick(now=15)
        sid=self.engine.sessions()[0]['id']
        own=[x for x in self.engine.records(sid) if not x['is_bot']][0]
        self.assertIsNone(own['intent_choice'])
        self.assertIsNone(own['response_time'])
        self.assertEqual(own['executed_choice'],0)
        self.assertEqual(own['choice_source'],'timeout')
        self.assertEqual(own['wealth_after'],550)
        self.engine.interrupt_running_after_restart()
        self.assertEqual(self.engine.view(code,token)['phase'],'interrupted')
        self.assertEqual(len(self.engine.records(sid)),8)

    def test_count_from_four_first_notice_six_prior_condition_mean(self):
        code,token=self.bot_room(feedback=True)
        self.enter_main(code,token)
        with self.engine.transaction(code) as (_,s):
            # Controlled fixture: only turn 2 has newly published information before choice.
            for p in s['players']: p['schedule']=[1]
        for rt in [10,10,10,1,1]: self.finish_turn(code,token,rt=rt)
        state=self.engine.view(code,token)
        self.assertEqual(state['turn'],6)
        self.engine.submit(code,token,1,6,'main',0,1,now=state['deadline']-14)
        self.engine.tick(now=state['deadline'])
        self.assertTrue(self.engine.view(code,token)['result']['notice'])
        sid=self.engine.sessions()[0]['id']
        own=[x for x in self.engine.records(sid) if not x['is_bot'] and x['stage']=='main']
        self.assertEqual([x['period'] for x in own if x['rt_notice_trigger']],[6])
        self.assertEqual(own[3]['rt_baseline_mean'],10)
        self.assertEqual(own[5]['rt_baseline_mean'],5.5)
        self.assertEqual(own[5]['rt_baseline_n'],4)

    def test_result_confirmation_is_first_only_and_phase_guarded(self):
        code,token=self.bot_room()
        self.engine.tick(now=15)
        self.engine.confirm_result(code,token,0,1,'practice',1,now=16)
        self.engine.confirm_result(code,token,0,1,'practice',2,now=17)
        self.assertEqual(self.engine.view(code,token)['result']['result_review_time'],1)
        with self.assertRaises(ValueError):
            self.engine.confirm_result(code,token,0,1,'practice',1,now=30)

    def test_histogram_is_anonymous_and_uses_original_bin_edges(self):
        distribution=self.engine.distribution([500,505,510,510,510,515,520,520])
        self.assertEqual(distribution['bin_width'],5)
        self.assertEqual([b['count'] for b in distribution['bins']],[1,1,3,3])
        self.assertEqual(self.engine.distribution([500]*8)['bins'],[])
        code,token=self.bot_room()
        self.engine.tick(now=15)
        view=self.engine.view(code,token)
        self.assertNotIn('published_wealths',view)
        self.assertEqual(sum(b['count'] for b in view['published_distribution']['bins']),8)

    def test_participant_stop_preserves_answers_without_fabricating_results(self):
        code,token=self.bot_room()
        self.engine.submit(code,token,0,1,'practice',1,1,now=1)
        self.assertTrue(self.engine.stop(code,token,now=2))
        sid=self.engine.sessions()[0]['id']
        records=self.engine.records(sid)
        own=next(x for x in records if not x['is_bot'])
        self.assertEqual(own['intent_choice'],1)
        self.assertEqual(own['response_time'],1)
        self.assertIsNone(own['executed_choice'])
        self.assertIsNone(own['result'])
        self.assertIsNone(own['wealth_after'])
        self.assertEqual(own['record_status'],'aborted_before_result')
        self.assertEqual(self.engine.view(code,token)['wealth'],500)
        self.engine.tick(now=999)
        self.assertEqual(self.engine.view(code,token)['phase'],'aborted')
        self.assertFalse(self.engine.stop(code,token,now=1000))
        self.assertEqual(len(self.engine.records(sid)),8)
        with self.assertRaises(ValueError):
            self.engine.submit(code,token,0,1,'practice',0,1,now=3)

    def test_stop_after_result_keeps_original_records_and_mixed_csv_exports(self):
        code,token=self.bot_room()
        self.finish_turn(code,token)
        sid=self.engine.sessions()[0]['id']
        previous=self.engine.records(sid)
        self.engine.stop(code,administrator=True,now=31)
        self.assertEqual(self.engine.records(sid)[:8],previous)
        rows=list(csv.DictReader(io.StringIO(self.engine.export_csv(sid).decode('utf-8-sig'))))
        self.assertEqual(len(rows),16)
        self.assertEqual(sum(r['record_status']=='finalized' for r in rows),8)
        self.assertEqual(sum(r['record_status']=='aborted_before_result' for r in rows),8)

    def test_stop_permissions_and_restart_preserve_pending_answers(self):
        code,token=self.bot_room()
        other,other_token=self.bot_room()
        with self.assertRaises(PermissionError): self.engine.stop(code,other_token)
        self.engine.submit(code,token,0,1,'practice',0,1,now=1)
        self.engine.interrupt_running_after_restart()
        self.assertEqual(self.engine.view(code,token)['phase'],'interrupted')
        sid=next(x['id'] for x in self.engine.sessions() if x['code']==code)
        own=next(x for x in self.engine.records(sid) if not x['is_bot'])
        self.assertEqual(own['intent_choice'],0)
        self.assertIsNone(own['wealth_after'])

    def test_participant_labels_are_unique_within_room(self):
        code=self.engine.create('human')
        token=self.engine.join(code,'P01')
        with self.assertRaises(ValueError): self.engine.join(code,'P01')
        with self.assertRaises(ValueError): self.engine.join(code,'=SUM(1,2)')
        self.assertEqual(self.engine.view(code,token)['player_number'],1)

    def test_admin_endpoints_require_login_and_relogin_reads_saved_records(self):
        code,token=self.bot_room()
        self.engine.tick(now=15)
        password='runtime-test-password-only'
        http=make_server(self.engine,password,port=0)
        thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start()
        base=f'http://127.0.0.1:{http.server_port}'
        try:
            with self.assertRaises(urllib.error.HTTPError) as error:
                urllib.request.urlopen(base+'/api/admin/sessions')
            self.assertEqual(error.exception.code,403)
            req=urllib.request.Request(base+'/api/admin/login',json.dumps({'password':password}).encode(),{'Content-Type':'application/json'})
            with urllib.request.urlopen(req) as response: admin=json.load(response)['token']
            req=urllib.request.Request(base+'/api/admin/sessions',headers={'Authorization':'Bearer '+admin})
            with urllib.request.urlopen(req) as response: sessions=json.load(response)
            self.assertEqual(sessions[0]['rows'],8)
            bad=urllib.request.Request(base+'/api/admin/stop',json.dumps({'code':code}).encode(),{'Content-Type':'application/json'})
            with self.assertRaises(urllib.error.HTTPError) as unauthorized: urllib.request.urlopen(bad)
            self.assertEqual(unauthorized.exception.code,403)
            req=urllib.request.Request(base+'/api/admin/stop',json.dumps({'code':code}).encode(),{'Content-Type':'application/json','Authorization':'Bearer '+admin})
            with urllib.request.urlopen(req) as response: self.assertTrue(json.load(response)['ok'])
            self.assertEqual(self.engine.view(code,token)['phase'],'aborted')
            self.assertEqual(len(self.engine.records(sessions[0]['id'])),8)
            with urllib.request.urlopen(base+'/') as response: self.assertIn('参加コード'.encode(),response.read())
        finally:
            http.shutdown();thread.join();http.server_close()


if __name__=='__main__': unittest.main()
