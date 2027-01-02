"""Selected criteria remain independent; early rule support never invokes models."""
import copy,unittest
from engine import Experiment
from runtime_config import read_support_rules
import support


class FocusedSupportTests(unittest.TestCase):
    def setUp(self):
        self.rules=read_support_rules()
        self.s=dict(stage='main',turn=2,main_turns=12,support_intensity='C',condition='normal',participant_profile=dict(ct_median=5,prediction=dict(intercept=-4,beta={})),
                    support_settings=dict(goal='固定しない',target=0,budget=0,main=dict(key='直前人数',threshold=6,operator='以上',action='投資'),secondary=dict(key='公開順位',threshold=7,operator='以上',action='非投資')))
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
        self.s['support_settings']['goal']='固定しない'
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
            self.assertEqual([r['id'] for r in rows],['RANK_BELOW'])
            self.assertIn('ターン1終了時',rows[0]['text']);self.assertIn('順位は8位',rows[0]['text'])
            if goal=='上位４位':
                self.assertIn('40〜45ポイント',rows[0]['text']);self.assertNotIn('首位',rows[0]['text'])
            elif goal=='最下位回避':
                self.assertIn('７位相当の資産まで、あと約10〜15ポイント',rows[0]['text']);self.assertNotIn('首位',rows[0]['text'])
            else:self.assertIn('65〜70ポイント',rows[0]['text'])
            for phrase in ('目標の範囲','非投資なら','投資成功なら','失敗なら'):self.assertNotIn(phrase,rows[0]['text'])

    def test_equal_published_wealth_is_reported_as_a_tie(self):
        self.s['support_settings'].update(goal='１位',main={'key':'なし'},secondary={'key':'なし'})
        self.p.update(published=[500]*8,published_turn=1)
        rows=self.messages()
        self.assertIn('同率１位',rows[0]['text']);self.assertNotIn('1〜8',rows[0]['text'])

    def test_every_check_criterion_in_either_role_reports_each_matching_observation(self):
        cases=[dict(key='直前人数',threshold=6,operator='以上'),
               dict(key='直前成否',result='失敗'),
               dict(key='公開順位',threshold=7,operator='以上'),
               dict(key='公開首位差',threshold=60,operator='以上'),
               dict(key='公開からの経過',threshold=0,operator='以上'),
               dict(key='次の公開まで',threshold=2,operator='以下'),
               dict(key='投資履歴',method='rate',trend='投資傾向',length=1),
               dict(key='投資履歴',method='streak',trend='投資傾向',length=1)]
        self.s.update(support_intensity='A');self.history[-1]['result']='Failure'
        self.p.update(published=[500,510,520,530,540,550,560,570],published_turn=1)
        for role,suffix in [('main','MAIN'),('secondary','SUB')]:
            for c in cases:
                self.s['support_settings'].update(goal='固定しない',main={'key':'なし'},secondary={'key':'なし'})
                self.s['support_settings'][role]=dict(c,action='確認のみ')
                for choice in (0,1):
                    with self.subTest(role=role,key=c['key'],choice=choice):
                        rows=self.messages(choice)
                        self.assertEqual([r['id'] for r in rows],['C_'+suffix+'_INFO'])
                        self.assertTrue(rows[0]['text'])
                        self.assertNotIn('確認して',rows[0]['text'])
                        if c['key']=='直前成否':self.assertEqual(rows[0]['text'],'直前の投資は失敗でした。')

    def test_a_selected_goal_is_always_mentioned_after_a_choice_in_each_turn(self):
        self.s.update(support_intensity='A');self.s['support_settings'].update(main={'key':'なし'},secondary={'key':'なし'},target=600,budget=600)
        for goal in ('１位','上位４位','最下位回避','到達資産','最大罰金'):
            self.s['support_settings']['goal']=goal
            for turn in range(1,13):
                self.s['turn']=turn
                self.p.update(published=None if turn==1 else [500,510,520,530,540,550,560,570],published_turn=None if turn==1 else 1)
                with self.subTest(goal=goal,turn=turn):self.assertTrue(any(r['group']=='goal' for r in self.messages()))

    def test_rank_goal_says_reached_below_or_waiting_without_disappearing(self):
        self.s['support_settings'].update(goal='１位',main={'key':'なし'},secondary={'key':'なし'})
        self.assertEqual([r['id'] for r in self.messages()],['RANK_WAIT'])
        self.p.update(published=[580,500,510,520,530,540,550,560],published_turn=1)
        self.assertIn('この調子',self.messages()[0]['text'])
        self.assertEqual(self.messages()[0]['id'],'RANK_REACHED')
        self.p.update(published=[500,510,520,530,540,550,560,570],published_turn=1)
        self.assertIn('まだ届いていません',self.messages()[0]['text'])

    def test_top_four_switches_between_fourth_and_fifth_position(self):
        self.s['support_settings'].update(goal='上位４位',main={'key':'なし'},secondary={'key':'なし'})
        cases=[([600,500,510,520,530,540,550,560],'５位相当の資産を約65〜70ポイント上回'),
               ([500,510,520,530,540,550,560,570],'あと約40〜45ポイント'),
               ([540,500,510,520,530,550,560,570],'５位相当の資産を約5〜10ポイント上回')]
        for values,phrase in cases:
            self.p.update(published=values,published_turn=1,wealth=999)
            with self.subTest(values=values):
                text=''.join(r['text'] for r in self.messages())
                self.assertIn(phrase,text);self.assertIn('ターン1終了時',text);self.assertNotIn('首位',text)

    def test_fourth_place_margin_uses_only_the_public_bin_not_hidden_exact_wealth(self):
        self.s['support_settings'].update(goal='上位４位',main={'key':'なし'},secondary={'key':'なし'})
        self.p.update(published=[500,531,541,551,561,571,581,591],published_turn=1)
        first=self.messages()
        self.p['published']=[500,531,541,551,564,571,581,591]
        self.assertEqual(self.messages(),first)

    def test_top_four_waits_for_its_own_border_not_the_leader(self):
        self.s['support_settings'].update(goal='上位４位',main={'key':'なし'},secondary={'key':'なし'})
        text=''.join(r['text'] for r in self.messages())
        self.assertIn('４位・５位の目安',text);self.assertNotIn('首位',text)

    def test_lowest_avoidance_compares_to_minimum_or_seventh_without_hidden_precision(self):
        self.s['support_settings'].update(goal='最下位回避',main={'key':'なし'},secondary={'key':'なし'})
        self.p.update(published=[600,500,510,520,530,540,550,560],published_turn=1)
        self.assertIn('最下位の資産を約100ポイント上回',self.messages()[0]['text'])
        self.p['published']=[500,511,521,531,541,551,561,571]
        first=self.messages()
        self.assertIn('７位相当の資産まで、あと約10〜15ポイント',first[0]['text'])
        self.p['published']=[500,514,521,531,541,551,561,571]
        self.assertEqual(self.messages(),first)
        self.p['published']=[500]*8
        self.assertIn('７位相当の資産と同額',self.messages()[0]['text'])


if __name__=='__main__':unittest.main()
