"""Synthetic-only checks for game boundaries, imagined yen, and readiness."""
import csv
import io
import json
from pathlib import Path
import tempfile
import unittest

from engine import Experiment


class SettlementTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory()
        self.engine=Experiment(Path(self.folder.name)/'synthetic.sqlite3')
        self.code=self.engine.create('human',now=0,durations=dict(decision=2,result=2,rest=120))
        self.labels=['J','K','L','M','N','P','Q','R']
        self.tokens=[self.engine.join(self.code,label) for label in self.labels]
        for token in self.tokens:
            self.engine.ready(self.code,token,now=0)

    def tearDown(self):
        self.folder.cleanup()

    def state(self, i=0):
        return self.engine.view(self.code,self.tokens[i],now=0)

    def play(self, choices, advance_result=True):
        state=self.state()
        for token,choice in zip(self.tokens,choices):
            self.engine.submit(self.code,token,state['game'],state['turn'],state['stage'],choice,.5,
                               now=state['deadline']-1.5)
        self.engine.tick(now=state['deadline'])
        if advance_result:
            self.engine.tick(now=self.state()['deadline'])

    def enter_main(self):
        for _ in range(3):
            self.play([1]*8)  # These investments must never count toward a main-game fine.
        for token in self.tokens:
            self.engine.ready(self.code,token,now=100)

    def finish_game(self, *, ties=False, invest=True):
        for turn in range(1,16):
            self.play([int(invest and turn<=i) for i in range(8)])
        with self.engine.transaction(self.code) as (_,s):
            for i,p in enumerate(s['players']):
                p['wealth']=8000-i*1000
            if ties:
                s['players'][3]['wealth']=s['players'][2]['wealth']
                s['players'][5]['wealth']=s['players'][4]['wealth']
        self.play([0]*7+[int(invest)],advance_result=False)

    def test_all_reward_tiers_fines_and_persistent_records(self):
        self.enter_main()
        self.finish_game()
        counts=[0,1,2,3,4,5,6,8]
        amounts=[3000,1500,1000,0,200,300,420,640]
        for i in range(8):
            summary=self.state(i)['game_summary']
            self.assertEqual(summary['rank'],i+1)
            self.assertEqual(summary['investment_count'],counts[i])
            self.assertEqual(summary['settlement']['amount_yen'],amounts[i])
            self.assertEqual(summary['settlement']['signed_amount_yen'],
                             amounts[i] if i<4 else -amounts[i])
            self.assertTrue(summary['settlement']['hypothetical_only'])
            self.assertAlmostEqual(summary['wealth'],(8000-i*1000)*(1.16 if i==7 else 1.1))
        sid=self.engine.sessions()[0]['id']
        reopened=Experiment(self.engine.path)
        self.assertEqual(reopened.view(self.code,self.tokens[7])['game_summary'],self.state(7)['game_summary'])
        rows=list(csv.DictReader(io.StringIO(reopened.export_csv(sid).decode('utf-8-sig'))))
        last=[r for r in rows if r['stage']=='main' and r['period']=='16' and r['participant_label']=='R'][0]
        self.assertEqual(last['game_investment_count'],'8')
        self.assertEqual(json.loads(last['hypothetical_settlement'])['amount_yen'],640)
        # No group member IDs, readiness labels, or investment histories leak via participant state.
        self.assertNotIn('unready_participants',self.state())
        self.assertNotIn('players',self.state())

    def test_ties_keep_competition_rank_and_same_reward_condition(self):
        self.enter_main()
        self.finish_game(ties=True)
        for i in (2,3):
            s=self.state(i)['game_summary']
            self.assertEqual(s['rank'],3)
            self.assertEqual(s['settlement']['amount_yen'],1000)
        for i,amount in ((4,200),(5,250)):
            s=self.state(i)['game_summary']
            self.assertEqual(s['rank'],5)
            self.assertEqual(s['settlement']['kind'],'fine')
            self.assertEqual(s['settlement']['amount_yen'],amount)

    def test_break_waits_for_minimum_time_and_all_ready_with_admin_visibility(self):
        self.enter_main()
        self.finish_game()
        final=self.state()['game_summary']
        self.engine.tick(now=self.state()['deadline'])
        rest=self.state()
        self.assertEqual(rest['phase'],'break')
        self.assertEqual(rest['game_summary'],final)
        for token in self.tokens[:-1]:
            self.engine.ready(self.code,token,now=rest['deadline']-1)
        admin=self.engine.sessions()[0]
        self.assertEqual(admin['ready_count'],7)
        self.assertEqual(admin['unready_participants'],['R'])
        self.assertEqual(admin['expected_participants'],8)
        self.engine.tick(now=rest['deadline']+100)
        self.assertEqual(self.state()['phase'],'break')
        self.engine.ready(self.code,self.tokens[-1],now=rest['deadline']+101)
        self.assertEqual(self.state()['phase'],'decision')
        self.assertEqual(self.state()['game'],2)
        self.assertIsNone(self.state()['game_summary'])

    def test_ready_early_cannot_shorten_rest_and_counts_reset_per_game(self):
        self.enter_main()
        self.finish_game()
        self.engine.tick(now=self.state()['deadline'])
        rest=self.state()
        for token in self.tokens:
            self.engine.ready(self.code,token,now=rest['deadline']-1)
        self.assertEqual(self.state()['phase'],'break')
        self.engine.tick(now=rest['deadline'])
        self.finish_game(invest=False)
        final=self.state(7)['game_summary']
        self.assertEqual(final['investment_count'],0)
        self.assertEqual(final['settlement']['kind'],'fine')
        self.assertEqual(final['settlement']['amount_yen'],0)

    def test_finished_game_retains_final_summary_and_abort_does_not_invent_one(self):
        self.enter_main()
        for game in range(1,4):
            self.finish_game()
            self.engine.tick(now=self.state()['deadline'])
            if game<3:
                rest=self.state()
                for token in self.tokens:
                    self.engine.ready(self.code,token,now=rest['deadline'])
        self.assertEqual(self.state()['phase'],'finished')
        self.assertEqual(self.state()['game_summary']['settlement']['amount_yen'],3000)
        code=self.engine.create('bot',now=0)
        token=self.engine.join(code)
        self.engine.ready(code,token,now=0)
        self.engine.stop(code,token,now=1)
        self.assertIsNone(self.engine.view(code,token)['game_summary'])

    def test_legacy_room_does_not_gain_new_money_condition(self):
        # Simulate a session created before this feature was installed.
        with self.engine.transaction(self.code) as (_,s):
            del s['settlement_rule']
        self.enter_main()
        self.finish_game()
        self.assertIsNone(self.state()['game_summary']['settlement'])
        self.assertIsNone(self.state()['settlement_rule'])

    def test_previous_flat_fine_room_keeps_its_original_rule(self):
        with self.engine.transaction(self.code) as (_,s):
            s['settlement_rule']='rank-reward-fine-20261221'
        self.enter_main()
        self.finish_game()
        summary=self.state(7)['game_summary']
        self.assertEqual(summary['investment_count'],8)
        self.assertEqual(summary['settlement']['amount_yen'],800)
        self.assertEqual(summary['settlement']['fine_rank_multiplier'],1)

    def test_sixteen_investments_in_eighth_place_have_maximum_fine_1280(self):
        self.enter_main()
        for _ in range(15):
            self.play([1]*8)
        with self.engine.transaction(self.code) as (_,s):
            s['players'][-1]['wealth']=1.
        self.play([1]*8,advance_result=False)
        summary=self.state(7)['game_summary']
        self.assertEqual(summary['rank'],8)
        self.assertEqual(summary['investment_count'],16)
        self.assertEqual(summary['settlement']['amount_yen'],1280)
        self.assertEqual(summary['settlement']['fine_unit_yen'],10)
        self.assertEqual(summary['settlement']['fine_rank_multiplier'],8)
        self.assertEqual(summary['settlement']['fine_per_investment_yen'],80)


if __name__=='__main__':
    unittest.main(verbosity=2)
