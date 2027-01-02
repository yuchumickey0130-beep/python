"""Selected criteria remain independent; early rule support never invokes models."""
import copy,unittest
from engine import Experiment
from runtime_config import read_support_rules
import support


class FocusedSupportTests(unittest.TestCase):
    def setUp(self):
        self.rules=read_support_rules()
        self.s=dict(stage='main',turn=2,main_turns=12,support_intensity='C',condition='normal',participant_profile=dict(ct_median=5,prediction=dict(intercept=-4,beta={})),
                    support_settings=dict(goal='１位',target=0,budget=0,main=dict(key='直前人数',threshold=6,operator='以上',action='投資'),secondary=dict(key='公開順位',threshold=7,operator='以上',action='非投資')))
        self.p=dict(number=1,wealth=500,published=None,published_turn=None,schedule=[1,4,8,10,11])
        self.history=[dict(period=1,executed_choice=1,result='Success',num_invested=6,response_time=10,fresh_public_before=False)]
    def messages(self,choice=1):return support.messages(self.s,self.p,self.history,choice,10,self.rules,Experiment.distribution)[0]
    def test_matching_number_criterion_is_reported_even_if_other_rank_criterion_is_unknown(self):
        rows=self.messages();self.assertEqual([r['id'] for r in rows],['C_MAIN_MATCH'])
        self.assertEqual(rows[0]['group'],'criterion');self.assertIn('6人',rows[0]['text']);self.assertNotIn('分かりません',rows[0]['text'])
    def test_outside_condition_reports_only_the_observed_value_for_either_choice(self):
        self.history[-1]['num_invested']=5
        for choice in (0,1):
            rows=self.messages(choice);self.assertEqual([r['id'] for r in rows],['C_MAIN_INFO'])
            self.assertEqual(rows[0]['text'],'直前の投資人数は5人です。')
    def test_mismatch_remains_a_criterion_card_with_its_own_evidence(self):
        rows=self.messages(0);self.assertEqual([r['id'] for r in rows],['C_MAIN']);self.assertIn('6人',rows[0]['text'])
    def test_unknown_first_turn_has_no_filler_or_separate_fact_card(self):
        self.s['turn']=1;self.history=[]
        self.assertEqual(self.messages(),[])
    def test_first_three_turns_allow_goal_or_criterion_support_but_no_model_notifications(self):
        for stage in ('main','practice'):
            for turn in (1,2,3):
                self.s.update(stage=stage,turn=turn)
                self.s['support_settings'].update(goal='到達資産',target=550)
                rows=self.messages()
                self.assertTrue(rows);self.assertTrue(all(r['group'] in ('criterion','goal') for r in rows))
        self.s.update(stage='main',turn=4)
        self.assertIn('MODEL_LOW',[r['id'] for r in self.messages()])
    def test_no_selected_criteria_or_goal_produces_no_generic_support(self):
        self.s['support_intensity']='A';self.s['turn']=6
        self.s['support_settings'].update(goal='固定しない',main={'key':'なし'},secondary={'key':'なし'})
        self.assertEqual(self.messages(),[])
    def test_public_fact_is_inside_selected_criterion_and_uses_the_published_time(self):
        self.s['support_settings'].update(goal='固定しない',main=dict(key='公開順位',threshold=7,operator='以上',action='非投資'),secondary={'key':'なし'})
        self.p.update(published=[500,510,520,530,540,550,560,570],published_turn=1)
        rows=self.messages(0);self.assertEqual([r['id'] for r in rows],['C_MAIN_MATCH'])
        self.assertIn('ターン1終了時',rows[0]['text']);self.assertTrue(all(r['group']=='criterion' for r in rows))
    def test_last_turn_has_no_next_publication_rule_without_an_actual_next_publication(self):
        self.s.update(turn=12,support_intensity='A')
        self.s['support_settings'].update(goal='固定しない',main=dict(key='次の公開まで',threshold=1,operator='以下',action='非投資'),secondary={'key':'なし'})
        self.assertEqual(self.messages(),[])

    def test_checking_means_facts_not_a_request_to_check(self):
        self.s['support_settings']['main']['action']='確認のみ'
        for count in (5,6,7):
            self.history[-1]['num_invested']=count
            for choice in (0,1):
                rows=self.messages(choice)
                self.assertEqual(rows,[dict(id='C_MAIN_INFO',group='criterion',text=f'直前の投資人数は{count}人です。')])

    def test_all_condition_types_do_not_infer_the_converse(self):
        self.s['support_settings'].update(goal='固定しない',secondary={'key':'なし'})
        self.p.update(published=[500,510,520,530,540,550,560,570],published_turn=1)
        cases=[dict(key='直前人数',threshold=7,operator='以上'),
               dict(key='直前成否',result='失敗'),
               dict(key='公開順位',threshold=4,operator='以下'),
               dict(key='公開首位差',threshold=100,operator='以上'),
               dict(key='公開からの経過',threshold=1,operator='以上'),
               dict(key='次の公開まで',threshold=1,operator='以下'),
               dict(key='投資履歴',method='rate',trend='非投資傾向',length=3)]
        for c in cases:
            for action in ('投資','非投資'):
                self.s['support_settings']['main']=dict(c,action=action)
                for choice in (0,1):
                    with self.subTest(key=c['key'],action=action,choice=choice):
                        rows=self.messages(choice)
                        self.assertEqual([r['id'] for r in rows],['C_MAIN_INFO'])
                        self.assertNotIn('異なる',rows[0]['text']);self.assertNotIn('当てはま',rows[0]['text'])

    def test_a_known_rank_range_is_information_even_when_it_crosses_the_threshold(self):
        self.s['support_settings'].update(goal='固定しない',main=dict(key='公開順位',threshold=5,operator='以上',action='投資'),secondary={'key':'なし'})
        self.p.update(published=[500,501,502,503,504,510,515,520],published_turn=1)
        rows=self.messages(0)
        self.assertEqual([r['id'] for r in rows],['C_MAIN_INFO'])
        self.assertIn('4〜8位',rows[0]['text']);self.assertNotIn('異なる',rows[0]['text'])

    def test_rank_goals_report_public_rank_and_leader_gap_not_generic_payoffs(self):
        self.s['support_settings'].update(main={'key':'なし'},secondary={'key':'なし'})
        self.p.update(published=[500,510,520,530,540,550,560,570],published_turn=1)
        for goal in ('１位','上位４位','最下位回避'):
            self.s['support_settings']['goal']=goal
            rows=self.messages()
            self.assertEqual([r['id'] for r in rows],['RANK_INFO'])
            self.assertIn('ターン1終了時',rows[0]['text']);self.assertIn('順位は8位',rows[0]['text'])
            self.assertIn('65〜70ポイント',rows[0]['text'])
            for phrase in ('目標の範囲','非投資なら','投資成功なら','失敗なら'):self.assertNotIn(phrase,rows[0]['text'])

    def test_equal_published_wealth_is_reported_as_a_tie(self):
        self.s['support_settings'].update(main={'key':'なし'},secondary={'key':'なし'})
        self.p.update(published=[500]*8,published_turn=1)
        rows=self.messages()
        self.assertIn('同率１位',rows[0]['text']);self.assertNotIn('1〜8',rows[0]['text'])


if __name__=='__main__':unittest.main()
