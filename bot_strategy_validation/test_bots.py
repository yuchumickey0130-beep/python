"""Independent source-based examples and experiment invariants; synthetic data only."""
import csv
from fractions import Fraction as F
import json
from pathlib import Path
import random
import tempfile
import unittest

from bots import (CombinedScore, CrowdEMA, CrowdProbability, Observation, OwnWindow,
                  Publication, RankResponse, WinSwitch, make_strategy, provisional_rank,
                  sample_choice, Decision)
from simulation import histogram, publication_schedule, settle, simulate_run, write_experiment


def view(turn=2, crowd=5, choices=None, results=None, publication=None, wealth=10):
    if choices is None:
        choices = [1] * (turn-1)
    if results is None:
        results = ['Success' if c else 'NotInvested' for c in choices]
    return Observation(turn, F(wealth), tuple(choices), tuple(results),
                       tuple([crowd] * (turn-1)), publication)


class PolicyExamples(unittest.TestCase):
    def test_first_actions_match_source(self):
        obs = Observation(1, F(500), next_publication_turn=1)
        probabilities = {sid: make_strategy(sid).decide(obs).probability
                         for sid in ('S1','S2','S3','S4','S5','S6','S7','S8')}
        self.assertEqual(probabilities['S6'], F(7,10))
        self.assertTrue(all(p == 1 for sid, p in probabilities.items() if sid != 'S6'))

    def test_s1_ignores_bad_outcome_and_crowding_s2_boundary(self):
        bad = view(crowd=8, results=['Failure'])
        self.assertEqual(make_strategy('S1').decide(bad).probability, 1)
        self.assertEqual(make_strategy('S2').decide(view(crowd=5)).probability, 1)
        self.assertEqual(make_strategy('S2').decide(view(crowd=6)).probability, 0)

    def test_s3_uses_investment_window_and_probes_after_two_skips(self):
        bot = OwnWindow()
        self.assertEqual(bot.decide(view(results=['Failure'])).probability, 0)
        one_skip = view(3, choices=[1,0], results=['Failure','NotInvested'])
        two_skips = view(4, choices=[1,0,0], results=['Failure','NotInvested','NotInvested'])
        self.assertEqual(bot.decide(one_skip).probability, 0)
        self.assertEqual(bot.decide(two_skips).probability, 1)
        # Two successes out of three investments pass; one out of two does not.
        self.assertEqual(bot.decide(view(4, results=['Success','Failure','Success'])).probability, 1)
        self.assertEqual(bot.decide(view(3, results=['Failure','Success'])).probability, 0)
        # An old failure falls outside the last three investments.
        self.assertEqual(bot.decide(view(5, results=['Failure','Success','Failure','Success'])).probability, 1)

    def test_s4_updates_after_result_and_honors_inclusive_boundary(self):
        bot = CrowdEMA()
        self.assertEqual(bot.decide(view()).probability, 1)
        bot.update(1, 'Failure', 7)
        self.assertEqual(bot.mean, F(26,5))  # 5.2, checked from the source example weights.
        self.assertEqual(bot.decide(view()).probability, 0)
        bot.update(0, 'NotInvested', 2)
        self.assertEqual(bot.mean, F(98,25))  # 3.92.
        self.assertEqual(bot.decide(view()).probability, 1)
        bot.mean = F(9,2)
        self.assertEqual(bot.decide(view()).probability, 1)

    def test_histogram_and_estimated_rank_use_zero_origin_and_snapshot(self):
        pub = Publication(1, F(10), histogram([F(10)]*4+[F(15)]*4))
        self.assertEqual(pub.bins, ((2,4),(3,4)))
        self.assertEqual(provisional_rank(view(publication=pub)), F(11,14))
        # At the upper boundary of the lower bin, it is entirely below the observer.
        self.assertEqual(provisional_rank(view(publication=pub, wealth=15)), F(2,7))
        # After one completed turn the assumed interval becomes [11,16.5).
        at_lower = view(3, publication=pub, wealth=11)
        below_lower = view(3, publication=pub, wealth=F(1099,100))
        self.assertEqual(provisional_rank(at_lower), F(11,14))
        self.assertEqual(provisional_rank(below_lower), 1)
        equal = Publication(1, F(500), histogram([F(500)]*8))
        self.assertEqual(provisional_rank(view(publication=equal, wealth=500)), F(1,2))

    def test_s5_position_then_crowd_fallback_at_age_three(self):
        bot = RankResponse()
        equal = Publication(1, F(500), ((100,8),))
        self.assertEqual(bot.decide(view(publication=equal, wealth=500)).probability, 1)
        old = view(5, crowd=6, publication=equal, wealth=1)
        self.assertEqual(old.public_age, 3)
        self.assertEqual(bot.decide(old).probability, 0)
        self.assertEqual(bot.decide(view(5, crowd=5, publication=equal, wealth=1)).probability, 1)

    def test_s6_probability_table_update_clipping_and_draw_boundary(self):
        bot = CrowdProbability()
        for crowd, expected in ((0,F(9,10)),(3,F(9,10)),(4,F(4,5)),(5,F(3,5)),
                                (6,F(7,20)),(7,F(1,5)),(8,F(1,10))):
            self.assertEqual(bot.decide(view(crowd=crowd)).probability, expected)
        bot.update(1, 'Success', 6)
        self.assertEqual(bot.bias, F(1,20))
        bot.update(0, 'NotInvested', 6)
        self.assertEqual(bot.bias, F(1,20))
        bot.update(1, 'Failure', 6)
        self.assertEqual(bot.bias, F(-1,20))
        for _ in range(20):
            bot.update(1, 'Failure', 8)
        self.assertEqual(bot.bias, F(-3,10))
        self.assertEqual(bot.decide(view(crowd=8)).probability, F(1,20))
        for _ in range(30):
            bot.update(1, 'Success', 2)
        self.assertEqual(bot.bias, F(1,5))
        self.assertEqual(bot.decide(view(crowd=2)).probability, F(19,20))
        decision = Decision(F(3,5), 'test')
        self.assertEqual(sample_choice(decision, .6), 0)
        self.assertEqual(sample_choice(decision, .59), 1)

    def test_s7_noninvestment_does_not_count_as_investment_success(self):
        bot = WinSwitch()
        self.assertEqual(bot.decide(view(results=['Success'])).probability, 1)
        self.assertEqual(bot.decide(view(results=['Failure'])).probability, 0)
        for crowd, expected in ((3,1),(4,0)):
            self.assertEqual(bot.decide(view(crowd=crowd, choices=[0],
                                          results=['NotInvested'])).probability, expected)

    def test_s8_zero_score_means_noninvestment_and_old_rank_is_ignored(self):
        bot = CombinedScore()
        equal = Publication(3, F(500), ((100,8),))
        neutral = view(4, crowd=5, choices=[1,1,0],
                       results=['Success','Failure','NotInvested'], publication=equal, wealth=500)
        plan = bot.decide(neutral)
        self.assertEqual(plan.details['total'], 0)
        self.assertEqual(plan.probability, 0)
        favorable_crowd = view(4, crowd=4, choices=[1,1,0],
                       results=['Success','Failure','NotInvested'], publication=equal, wealth=500)
        self.assertEqual(bot.decide(favorable_crowd).probability, 1)
        old = Publication(1, F(500), ((100,8),))
        old_view = view(5, crowd=4, results=['Failure']*4, publication=old, wealth=1)
        plan = bot.decide(old_view)
        self.assertEqual(plan.details['rank_score'], 0)
        self.assertEqual(plan.details['total'], 0)
        self.assertEqual(plan.probability, 0)


class ExperimentInvariants(unittest.TestCase):
    def test_lottery_and_wealth_updates(self):
        for total in range(9):
            choices = [1]*total+[0]*(8-total)
            after, results, winners = settle([F(500)]*8, choices, random.Random(123))
            self.assertEqual(len(winners), min(4,total))
            self.assertEqual(results.count('Failure'), max(0,total-4))
            for i in range(8):
                expected = 550 if not choices[i] else (580 if i in winners else 500)
                self.assertEqual(after[i], expected)

    def test_schedule_gaps_and_publication_availability(self):
        run = simulate_run(20261207)
        for schedules in run['schedules'].values():
            for schedule in schedules.values():
                self.assertEqual((schedule[0], schedule[-1]), (1,15))
                self.assertEqual(sorted(b-a for a,b in zip(schedule,schedule[1:])), [2,3,4,5])
        for row in run['observations']:
            schedule = run['schedules'][str(row['game'])][row['bot_id']]
            previous = [t for t in schedule if t < row['turn']]
            expected = previous[-1] if previous else None
            self.assertEqual(row['last_public_turn'], expected)
            self.assertEqual(row['public_updated_after_turn'], int(row['turn'] in schedule))
            if expected is not None:
                self.assertEqual(row['public_age'], row['turn']-1-expected)
                self.assertLessEqual(row['public_age'], 4)
                self.assertEqual(sum(b['count'] for b in json.loads(row['histogram_before_json'])), 8)
            if row['turn'] == 16:
                self.assertEqual(row['last_public_turn'], 15)
                self.assertEqual(row['public_age'], 0)
                self.assertIsNone(row['time_to_public'])
        with self.assertRaises(ValueError):
            Observation(2,F(500),(1,),('Success',),(8,),Publication(2,F(500),((100,8),)))

    def test_complete_reproducible_three_games_and_reset(self):
        run = simulate_run(20261207)
        self.assertEqual(len(run['observations']), 384)
        self.assertEqual(len(run['truth']), 384)
        self.assertEqual(len(run['rounds']), 48)
        self.assertEqual(len(run['summaries']), 24)
        self.assertEqual(run, simulate_run(20261207))
        self.assertNotEqual(run['rounds'], simulate_run(20261208)['rounds'])
        for row, answer in zip(run['observations'],run['truth']):
            self.assertEqual(answer['strategy_id'],run['assignment'][row['bot_id']])
            if row['turn'] == 1:
                self.assertEqual(row['wealth_before'],'500')
                self.assertEqual(row['past_choices_json'],'[]')
                self.assertIsNone(row['last_public_turn'])
                self.assertIn(row['num_invested'],(7,8))
                state = json.loads(answer['internal_state_before_json'])
                if answer['strategy_id']=='S4':
                    self.assertEqual(state['crowd_ema']['decimal'],'4')
                if answer['strategy_id']=='S6':
                    self.assertEqual(state['probability_bias']['decimal'],'0')
            if answer['strategy_id'] != 'S6':
                self.assertIn(answer['true_investment_probability'],('0','1'))
                self.assertEqual(row['choice'],int(answer['true_investment_probability']))
                self.assertEqual(answer['choice_uniform_draw'],'')

    def test_observations_share_only_completed_history_and_hide_peer_state(self):
        run = simulate_run(77)
        rounds = {(r['game'],r['turn']): r for r in run['rounds']}
        own = {(r['game'],r['turn'],r['bot_id']): r for r in run['observations']}
        for row in run['observations']:
            expected_crowd = [sum(rounds[row['game'],t]['choices']) for t in range(1,row['turn'])]
            expected_own = [own[row['game'],t,row['bot_id']]['choice'] for t in range(1,row['turn'])]
            self.assertEqual(json.loads(row['past_crowd_counts_json']),expected_crowd)
            self.assertEqual(json.loads(row['past_choices_json']),expected_own)
        # The policy input type has no current peer actions, other wealth or future schedule vector.
        self.assertNotIn('other_wealths',Observation.__dataclass_fields__)
        self.assertNotIn('current_peer_choices',Observation.__dataclass_fields__)

    def test_output_separation_hashes_reproducibility_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as temporary:
            one,two = Path(temporary)/'one',Path(temporary)/'two'
            manifest = write_experiment(one, seed=45, replicates=2)
            write_experiment(two, seed=45, replicates=2)
            self.assertEqual(manifest['status'],'complete')
            self.assertEqual(manifest['observation_rows'],768)
            with (one/'observations.csv').open(encoding='utf-8-sig',newline='') as handle:
                reader = csv.DictReader(handle)
                self.assertNotIn('strategy_id',reader.fieldnames)
                self.assertNotIn('true_investment_probability',reader.fieldnames)
                self.assertNotIn('choice_uniform_draw',reader.fieldnames)
                self.assertNotIn('internal_state_before_json',reader.fieldnames)
                self.assertEqual(len(list(reader)),768)
            for relative,digest in manifest['generated_sha256'].items():
                import hashlib
                self.assertEqual(hashlib.sha256((one/relative).read_bytes()).hexdigest(),digest)
                self.assertEqual((one/relative).read_bytes(),(two/relative).read_bytes())
            with self.assertRaises(FileExistsError):
                write_experiment(one, seed=46)


if __name__ == '__main__':
    unittest.main()
