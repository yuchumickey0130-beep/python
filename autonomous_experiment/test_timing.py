"""Fixed deadlines, saved timing profiles, read-only polling and host-only cues."""
import concurrent.futures
import io,json,tempfile,time,unittest
from pathlib import Path
from engine import Experiment
from chimes import PhaseChimes
from webapp import ExperimentApp


class TimingTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory();self.engine=Experiment(Path(self.folder.name)/'test.sqlite3')
    def tearDown(self):self.folder.cleanup()
    def room(self,profile='standard',sound=False):
        code=self.engine.create('bot',now=0,timing_profile=profile,sound_notifications=sound)
        token=self.engine.join(code);self.engine.ready(code,token,now=0)
        return code,token

    def test_standard_accepts_slow_answers_and_waits_full_sixty_seconds(self):
        code,token=self.room();self.engine.submit(code,token,0,1,'practice',0,45,now=45)
        self.engine.tick(now=59.99);self.assertEqual(self.engine.view(code,token)['phase'],'decision')
        self.engine.tick(now=60);s=self.engine.view(code,token)
        self.assertEqual((s['phase'],s['deadline']),('result',75))
        self.engine.confirm_result(code,token,0,1,'practice',14,now=74)
        self.engine.tick(now=74.99);self.assertEqual(self.engine.view(code,token)['phase'],'result')
        self.engine.tick(now=75);self.assertEqual(self.engine.view(code,token)['turn'],2)
        record=next(r for r in self.engine.records(self.engine.sessions()[0]['id']) if not r['is_bot'])
        self.assertEqual((record['response_time'],record['decision_duration_seconds'],record['result_duration_seconds']),(45,60,15))
        self.assertEqual(record['timing_profile'],'standard')

    def test_quick_profile_deadlines_and_out_of_range_response(self):
        code,token=self.room('quick')
        self.assertEqual(self.engine.view(code,token)['deadline'],5)
        with self.assertRaises(ValueError):self.engine.submit(code,token,0,1,'practice',1,6,now=4)
        self.engine.submit(code,token,0,1,'practice',1,4,now=4)
        self.engine.tick(now=5);self.assertEqual(self.engine.view(code,token)['deadline'],10)
        with self.assertRaises(ValueError):self.engine.confirm_result(code,token,0,1,'practice',6,now=9)
        self.engine.tick(now=10);self.assertEqual(self.engine.view(code,token)['turn'],2)

    def test_explicit_pilot20_keeps_fixed_twenty_then_fifteen_seconds(self):
        code=self.engine.create('human',now=0,timing_profile='pilot20')
        tokens=[self.engine.join(code,f'QA{i}') for i in range(8)];token=tokens[0]
        for person in tokens:self.engine.ready(code,person,now=0)
        self.assertEqual(self.engine.view(code,token)['deadline'],20)
        with self.assertRaises(ValueError):self.engine.submit(code,token,0,1,'practice',1,21,now=19)
        self.engine.submit(code,token,0,1,'practice',1,19,now=19)
        self.engine.tick(now=19.99);self.assertEqual(self.engine.view(code,token)['phase'],'decision')
        self.engine.tick(now=20);self.assertEqual(self.engine.view(code,token)['deadline'],35)
        self.engine.tick(now=34.99);self.assertEqual(self.engine.view(code,token)['phase'],'result')
        self.engine.tick(now=35);self.assertEqual(self.engine.view(code,token)['turn'],2)
        records=self.engine.records(self.engine.sessions()[0]['id'])
        self.assertTrue(all(r['timing_profile']=='pilot20' and r['decision_duration_seconds']==20
                            and r['result_duration_seconds']==15 for r in records))

    def test_eight_people_finish_three_games_in_both_profiles_without_admin(self):
        for profile in ['pilot20','standard','quick']:
            code=self.engine.create('human',now=0,timing_profile=profile)
            tokens=[self.engine.join(code,f'QA{i}') for i in range(8)]
            for token in tokens:self.engine.ready(code,token,now=0)
            for _ in range(51):
                s=self.engine.view(code,tokens[0]);self.assertEqual(s['phase'],'decision')
                now=s['deadline']-s['durations']['decision']+1
                for token in tokens:self.engine.submit(code,token,s['game'],s['turn'],s['stage'],0,1,now=now)
                self.engine.tick(now=s['deadline']);result=self.engine.view(code,tokens[0])
                self.engine.tick(now=result['deadline']);next_state=self.engine.view(code,tokens[0])
                if next_state['phase'] in ['ready','break']:
                    ready_at=next_state['deadline'] if next_state['deadline'] is not None else result['deadline']
                    for token in tokens:self.engine.ready(code,token,now=ready_at)
            self.assertEqual(self.engine.view(code,tokens[0])['phase'],'finished')
            session=next(s for s in self.engine.sessions() if s['code']==code)
            reopened=Experiment(self.engine.path);records=reopened.records(session['id'])
            self.assertEqual(len(records),408)
            self.assertTrue(all(r['timing_profile']==profile for r in records))
            self.assertIn(b'decision_duration_seconds',reopened.export_csv(session['id']))

    def test_invalid_profiles_and_nonfinite_times_cannot_enter_logs(self):
        with self.assertRaises(ValueError):self.engine.create(timing_profile='anything')
        for value in [-1,0,float('nan'),float('inf'),True]:
            with self.assertRaises(ValueError):self.engine.create(durations=dict(decision=value,result=15,rest=120))
        code,token=self.room()
        for value in [float('nan'),float('inf'),True]:
            with self.assertRaises(ValueError):self.engine.submit(code,token,0,1,'practice',1,value,now=1)

    def test_eight_readers_are_not_blocked_by_an_uncommitted_writer(self):
        code=self.engine.create('human',now=0);tokens=[self.engine.join(code) for _ in range(8)]
        for token in tokens:self.engine.ready(code,token,now=0)
        with self.engine.connection() as writer:
            writer.execute('BEGIN IMMEDIATE')
            with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
                futures=[pool.submit(self.engine.view,code,t) for t in tokens]
                done,_=concurrent.futures.wait(futures,timeout=2)
                self.assertEqual(len(done),8)
                self.assertTrue(all(f.result()['phase']=='decision' for f in futures))

    def test_optional_host_cues_are_once_per_phase_and_ignore_past_events(self):
        calls=[];cues=PhaseChimes(self.engine,player=lambda kind:calls.append(kind) or True)
        quiet,quiet_token=self.room();self.assertEqual(cues.poll(),0)
        code,token=self.room(sound=True)
        self.assertEqual(cues.poll(),1);self.assertEqual(cues.poll(),0)
        self.engine.tick(now=60);self.assertEqual(cues.poll(),1)
        self.assertEqual(calls,['decision_started','result_finalized'])
        self.assertEqual(PhaseChimes(self.engine,player=lambda _:True).poll(),0)

    def test_sound_failure_does_not_stop_experiment(self):
        def unavailable(_):raise OSError('synthetic-no-sound')
        cues=PhaseChimes(self.engine,player=unavailable);code,token=self.room(sound=True)
        self.assertEqual(cues.poll(),0);self.engine.tick(now=60)
        self.assertEqual(cues.poll(),0);self.assertEqual(self.engine.view(code,token)['phase'],'result')

    def test_profile_is_per_session_and_previous_sessions_are_not_retimed(self):
        old=self.engine.create('bot',durations=dict(decision=15,result=15,rest=120))
        new=self.engine.create('bot');quick=self.engine.create('bot',timing_profile='quick')
        long=self.engine.create('bot',timing_profile='standard')
        sessions={s['code']:s for s in self.engine.sessions()}
        self.assertEqual([sessions[c]['durations']['decision'] for c in [old,new,quick,long]],[15,20,5,60])

    def test_api_profile_selection_logout_and_fresh_login_share_saved_records(self):
        app=ExperimentApp(self.engine,'synthetic-test-password')
        def req(path,data,token=''):
            raw=json.dumps(data).encode();status=[]
            env=dict(REQUEST_METHOD='POST',PATH_INFO=path,HTTP_HOST='127.0.0.1',CONTENT_TYPE='application/json',
                CONTENT_LENGTH=str(len(raw)),HTTP_AUTHORIZATION='Bearer '+token,**{'wsgi.input':io.BytesIO(raw)})
            body=b''.join(app(env,lambda s,h:status.append(int(s[:3]))));return status[0],json.loads(body)
        status,auth=req('/api/admin/login',{'password':'synthetic-test-password'});token=auth['token']
        status,room=req('/api/admin/create',{'mode':'bot','timing_profile':'quick'},token)
        self.assertEqual(status,200);self.assertEqual(self.engine.sessions()[0]['durations']['decision'],5)
        self.assertEqual(req('/api/admin/logout',{},token)[0],200)
        self.assertEqual(req('/api/admin/create',{'mode':'bot'},token)[0],403)
        status,new=req('/api/admin/login',{'password':'synthetic-test-password'});self.assertEqual(status,200)
        self.assertNotEqual(new['token'],token);self.assertEqual(len(self.engine.sessions()),1)
        status,created=req('/api/admin/create',{'mode':'bot'},new['token'])
        self.assertEqual(status,200)
        saved=next(s for s in self.engine.sessions() if s['code']==created['code'])
        self.assertEqual(saved['timing_profile'],'bot_collection20')
        self.assertEqual(saved['durations'],dict(decision=20,result=15,rest=120))


if __name__=='__main__':unittest.main(verbosity=2)
