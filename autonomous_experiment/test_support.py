"""Synthetic boundary cases for advice, anonymous information, and timing."""
import copy
import unittest
from engine import Experiment
from followup import win_probability,winners
from runtime_config import read_support_rules
import support


class SupportTests(unittest.TestCase):
    def setUp(self):
        self.rules=read_support_rules()
        self.player=dict(number=1,wealth=500,published=None,published_turn=None,schedule=[5,9])
        self.state=dict(turn=4,main_turns=11,condition='normal',accepted_traits=[],
            participant_profile=dict(ct_median=5,prediction=dict(intercept=0,beta={})),
            support_settings=dict(goal='最大罰金',budget=200,target=0,main={'key':'なし'},secondary={'key':'なし'}))
        self.history=[dict(period=i,executed_choice=1,result='Success',num_invested=5,
                           response_time=10,fresh_public_before=False) for i in range(1,4)]
    def ids(self,choice):
        messages,_=support.messages(self.state,self.player,self.history,choice,10,self.rules,Experiment.distribution)
        self.assertTrue(all('{' not in m['text'] for m in messages))
        return {m['id'] for m in messages}

    def test_budget_checks_are_conservative_not_hidden_current_rank(self):
        self.state['support_settings']['budget']=250
        self.assertIn('BUDGET_NEW_OVER',self.ids(1))  # Three prior investments => 240; fourth => 320.
        self.assertIn('BUDGET_WITHIN',self.ids(0))
        self.state['support_settings']['budget']=200
        self.assertIn('BUDGET_OLD_OVER',self.ids(0))
        self.state['support_settings']['budget']=320
        self.assertIn('BUDGET_EDGE',self.ids(1))

    def test_messages_can_coexist_and_use_relevant_criteria(self):
        main=dict(key='直前人数',action='非投資',threshold=5,operator='以上')
        self.state['support_settings']['main']=main
        ids=self.ids(1)
        self.assertTrue({'C_MAIN','BUDGET_OLD_OVER'}<=ids)
        self.assertNotIn('N_PAST',ids)
        self.assertFalse({'PUBLIC_NONE','SF_SUCCESS'}&ids)

    def test_bin_overlap_never_becomes_a_certain_rank_condition(self):
        self.player.update(published=[500,501,502,503,504,510,515,520],published_turn=3)
        bounds=support.public_bounds(self.player,Experiment.distribution)
        self.assertEqual(bounds['rank'],(4,8))
        ctx=dict(bounds=bounds)
        self.assertIsNone(support.condition(dict(key='公開順位',operator='以上',threshold=5),ctx))

    def test_timing_uses_larger_of_one_second_or_ten_percent(self):
        self.state['turn']=6
        for row in self.history:row['support_rt_direction']='short'
        self.history += [dict(self.history[-1],period=i) for i in (4,5)]
        self.assertEqual(support.rt_state(self.state,self.player,self.history,9.1),(None,0))
        self.assertEqual(support.rt_state(self.state,self.player,self.history,9)[0],'short')
        self.assertNotIn('TIME_SHORT',{m['id'] for m in support.messages(self.state,self.player,self.history,1,9,self.rules,Experiment.distribution)[0]})
        self.state['timing_interrupted']=True
        self.assertEqual(support.rt_state(self.state,self.player,self.history,5),(None,0))

    def test_conditional_success_probabilities_sum_to_exactly_four(self):
        for n in range(5,9):
            human=win_probability('bot_advantage',n);bot=(4-human)/(n-1)
            self.assertAlmostEqual(bot,2*human)
            human=win_probability('human_advantage',n);bot=(4-human)/(n-1)
            self.assertAlmostEqual(1-bot,2*(1-human))
            self.assertAlmostEqual(win_probability('normal',n),4/n)
        import random
        for n in range(1,9):
            people=[dict(id=str(i),bot=i!=0) for i in range(n)]
            for condition in ('normal','bot_advantage','human_advantage'):
                result=winners(people,condition,random.Random(123))
                self.assertEqual(len(result),min(n,4))
                self.assertTrue(result<={p['id'] for p in people})


if __name__=='__main__':unittest.main()
