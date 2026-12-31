"""Known boundary cases and saved study transitions for the three support levels."""
import copy
import itertools
import json
import tempfile
import unittest
from pathlib import Path
from engine import Experiment
from followup import COMMON_STUDY,SUPPORT_REVISION
from runtime_config import read_support_rules
from test_followup import bundle
import support


class IntensityBoundaryTests(unittest.TestCase):
    def setUp(self):self.rules=read_support_rules()
    def notices(self,level,p,choice,delta=None,turn=4,stage='main'):
        return support.model_notifications(dict(turn=turn,stage=stage,support_intensity=level),dict(probability=p,change_pp=delta),choice,self.rules)
    def test_A_never_notifies_and_C_excludes_only_exact_disagreement_tie(self):
        for p,choice,delta in itertools.product((0,.3,.5,.7,1),(0,1),(-100,0,100)):
            self.assertEqual(self.notices('A',p,choice,delta),[])
        for choice in (0,1):self.assertEqual(self.notices('C',.5,choice),[])
        self.assertEqual(self.notices('C',.49,1),['MODEL_LOW'])
        self.assertEqual(self.notices('C',.51,0),['MODEL_HIGH'])
    def test_boundaries_direction_and_overlap(self):
        self.assertEqual(self.notices('B',.3,1,20),['MODEL_LOW','MODEL_UP'])
        self.assertEqual(self.notices('B',.7,0,-20),['MODEL_HIGH','MODEL_DOWN'])
        self.assertEqual(self.notices('B',.3001,1,19.99),[])
        self.assertEqual(self.notices('B',.6999,0,-19.99),[])
        self.assertEqual(self.notices('C',.5,1,2.5),['MODEL_UP'])
        self.assertEqual(self.notices('C',.5,0,-2.5),['MODEL_DOWN'])
        self.assertEqual(self.notices('C',.5,1,2.49),[])
        for level in ('A','B','C'):
            self.assertEqual(self.notices(level,0,1,100,turn=3),[])
            self.assertEqual(self.notices(level,0,1,100,stage='practice'),[])
    def test_common_support_and_model_wording_are_identical_across_levels(self):
        player=dict(number=1,wealth=500,published=None,published_turn=None,schedule=[1,5,8,10,11])
        state=dict(turn=4,stage='main',main_turns=12,condition='normal',accepted_traits=['R'],
                   participant_profile=dict(ct_median=5,prediction=dict(intercept=-2,beta={})),
                   support_settings=dict(goal='固定しない',target=0,budget=0,main={'key':'なし'},secondary={'key':'なし'}))
        history=[dict(period=i,executed_choice=1,result='Success',num_invested=5,response_time=10,fresh_public_before=False,
                      support_prediction_probability=.5) for i in (1,2,3)]
        rendered={}
        for level in ('A','B','C'):
            rendered[level]=support.messages(dict(state,support_intensity=level),player,history,1,10,self.rules,Experiment.distribution)[0]
        common=lambda rows:[m for m in rows if m['group']!='model']
        self.assertEqual(common(rendered['A']),common(rendered['B']))
        self.assertEqual(common(rendered['B']),common(rendered['C']))
        self.assertEqual({m['id'] for m in rendered['A']},{'NORMAL_OTHER'})
        model=lambda rows:{m['id']:m['text'] for m in rows if m['group']=='model'}
        self.assertEqual(model(rendered['B']),model(rendered['C']))
        expected={r['id']:r['text'] for r in self.rules['scenes']}
        for m in rendered['C']:self.assertEqual(m['text'],expected[m['id']])
    def test_previous_zero_is_not_missing_and_reconstruction_uses_prior_publication(self):
        model=dict(intercept=0,beta={'R':1})
        s=dict(turn=4,participant_profile=dict(prediction=model,ct_median=5))
        p=dict(number=1,published=[100,200,300,400,500,600,700,800],published_turn=3,schedule=[1,3,7,9,11])
        old=dict(period=3,executed_choice=1,result='Success',num_invested=5,last_published_wealths=[500]*8,last_published_period=1)
        result=support.prediction_state(s,p,[old],Experiment.distribution)
        self.assertAlmostEqual(result['previous_probability'],support.probability(model,{'R':1}))
        old['support_prediction_probability']=0
        self.assertEqual(support.prediction_state(s,p,[old],Experiment.distribution)['previous_probability'],0)
        self.assertIsNone(support.prediction_state(s,p,[],Experiment.distribution)['previous_probability'])


class SavedIntensityStudyTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'qa.sqlite3'
        self.e=Experiment(self.path,profile_bundle=bundle(),support_rules=read_support_rules())
        self.e.create_followup_study(now=0)
    def tearDown(self):self.tmp.cleanup()
    def test_all_six_orders_balance_positions_and_are_saved_once(self):
        orders=[]
        for n in range(12):
            r=self.e.start_common_followup(f'QA{n:02}',True,now=0)
            with self.e.transaction(r['code']) as (_,s):
                orders.append(tuple(s['support_intensity_order']))
                self.assertEqual(s['condition_order'],['normal']*3)
                self.assertEqual(s['main_turns'],12)
                self.assertEqual(s['public_gaps'],[1,2,3,4])
            again=self.e.start_common_followup(f'QA{n:02}',True,now=1)
            with self.e.transaction(again['code']) as (_,s):self.assertEqual(tuple(s['support_intensity_order']),orders[-1])
        self.assertEqual(set(orders[:6]),set(itertools.permutations('ABC')))
        self.assertEqual(orders[:6],orders[6:])
        for block in (orders[:3],orders[3:6]):
            for position in range(3):self.assertEqual({o[position] for o in block},set('ABC'))
        for position in range(3):
            for level in 'ABC':self.assertEqual(sum(o[position]==level for o in orders[:6]),2)
    def test_recommendation_is_once_optional_and_does_not_invent_a_threshold(self):
        r=self.e.start_common_followup('QA00',True,now=0)
        setting=dict(goal='固定しない',target=0,budget=0,main={'key':'なし'},secondary={'key':'なし'})
        self.e.save_setup(r['code'],r['token'],'primary',dict(settings=setting),now=0)
        v=self.e.view(r['code'],r['token'],now=0)
        self.assertEqual(v['support_settings']['secondary']['key'],'直前人数')
        self.assertEqual(v['support_settings']['secondary']['action'],'確認のみ')
        self.assertFalse(v['secondary_recommendation']['threshold_is_personal_estimate'])
        self.e.save_setup(r['code'],r['token'],'profile',dict(secondary={'key':'なし'}),now=0)
        self.assertEqual(self.e.view(r['code'],r['token'],now=0)['phase'],'practice_ready')
        with self.assertRaises(ValueError):self.e.save_setup(r['code'],r['token'],'profile',dict(secondary={'key':'なし'}),now=1)
        empty=dict(participant_profile={'trait_candidates':[]},support_settings=setting)
        self.assertEqual(self.e.secondary_recommendation(empty)['criterion'],{'key':'なし'})
        same=dict(participant_profile=bundle()['profiles'][0],support_settings=dict(setting,main=dict(key='直前人数')))
        self.assertEqual(self.e.secondary_recommendation(same)['criterion'],{'key':'なし'})
    def test_revision_changes_future_enrolments_only_and_leaves_collection_unchanged(self):
        self.e.create_collection_study({'NEW1':True},now=0)
        with self.e.study('collection-20270115') as (_,c):collection=copy.deepcopy(c)
        with self.e.study(COMMON_STUDY) as (_,c):
            c.pop('support_revision');c['main_turns']=11;c['version']='legacy-frozen';c['rules'].pop('intensities')
        r=self.e.start_common_followup('QA00',True,now=0)
        with self.e.transaction(r['code']) as (_,s):original=copy.deepcopy(s)
        self.assertEqual(self.e.install_support_revision(now=1),1)
        self.assertEqual(self.e.install_support_revision(now=2),0)
        with self.e.transaction(r['code']) as (_,s):self.assertEqual(s,original)
        with self.e.study('collection-20270115') as (_,c):self.assertEqual(c,collection)
        second=self.e.start_common_followup('QA01',True,now=2)
        with self.e.transaction(second['code']) as (_,s):
            self.assertEqual(s['main_turns'],12);self.assertEqual(s['support_revision'],SUPPORT_REVISION)
        with self.e.transaction(r['code']) as (_,s):self.assertEqual(s['main_turns'],11)
    def test_first_game_and_each_later_game_use_the_saved_level(self):
        r=self.e.start_common_followup('QA00',True,now=0)
        with self.e.transaction(r['code']) as (db,s):
            expected=list(s['support_intensity_order'])
            for game in range(1,4):
                s.update(stage='main',game=game)
                self.e.followup_prepare_game(db,s,0)
                self.assertEqual(s['support_intensity'],expected[game-1])
                self.e.start_game(db,s,0)
                for p in s['players']:
                    self.assertEqual(p['schedule'][-1],11)
                    self.assertEqual(sorted(b-a for a,b in zip(p['schedule'],p['schedule'][1:])),[1,2,3,4])


if __name__=='__main__':unittest.main()
