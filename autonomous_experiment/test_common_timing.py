"""Past-only descriptive RT/CT notices shared by all model intensities."""
import copy,unittest
from engine import Experiment
from runtime_config import read_support_rules
import support

class CommonTimingTests(unittest.TestCase):
    def setUp(self):
        self.rules=read_support_rules()
        self.s=dict(stage='main',turn=7,main_turns=12,support_intensity='A',condition='normal',
            participant_profile=dict(ct_median=5,prediction=dict(intercept=0,beta={})),
            support_settings=dict(goal='固定しない',target=0,budget=0,main={'key':'なし'},secondary={'key':'なし'}))
        self.p=dict(number=1,wealth=500,published=None,published_turn=None,schedule=[1,4,8,10,11])
    def history(self,values):
        return [dict(period=i,executed_choice=1,result='Success',num_invested=5,response_time=10,
            fresh_public_before=False,result_review_time=value,visibility_condition='HIGH' if i in (1,4) else 'LOW',
            result_timing_interrupted=False) for i,value in enumerate(values,1)]
    def notices(self,h,rt=10):
        return [m for m in support.messages(self.s,self.p,h,1,rt,self.rules,Experiment.distribution)[0] if m['group']=='time']
    def test_ct_short_and_long_are_shared_and_begin_only_after_three_completed_reviews(self):
        for value,direction in [(6,'SHORT'),(15,'LONG')]:
            h=self.history([10,10,10,value,value,value]);results=[]
            for condition in 'ABC':
                self.s.update(turn=7,support_intensity=condition)
                rows=self.notices(h);results.append(rows)
                self.assertEqual([r['id'] for r in rows],['TIME_CT_'+direction])
                self.assertIn('同じ公開条件での過去平均',rows[0]['text'])
            self.assertEqual(results[0],results[1]);self.assertEqual(results[1],results[2])
            self.s['turn']=6;self.assertEqual(self.notices(h[:5]),[])
    def test_rt_is_restored_at_six_and_practice_never_notifies(self):
        h=self.history([10]*5)
        for row in h[3:]:row.update(response_time=6,support_rt_direction='short')
        self.s['turn']=6
        self.assertEqual([r['id'] for r in self.notices(h,6)],['TIME_SHORT'])
        self.s['stage']='practice';self.assertEqual(self.notices(h,6),[])
    def test_ct_uses_matching_public_condition_and_larger_threshold(self):
        h=self.history([20,5,5,18,4.5])
        self.assertEqual(support.ct_state(h[:4])['direction'],'short')
        self.assertEqual(support.ct_state(h[:4])['mean'],20)
        self.assertIsNone(support.ct_state(h)['direction'])
        for base,value in [(10,9.5),(20,18.5)]:
            self.assertIsNone(support.ct_state(self.history([base]*3+[value]*3))['direction'])
    def test_missing_interrupted_or_automatic_reviews_break_streak_without_imputation(self):
        h=self.history([10,10,10,6,6,6])
        for patch in [dict(result_review_time=None),dict(result_timing_interrupted=True),dict(result_exit_source='timeout')]:
            rows=copy.deepcopy(h);rows[-1].update(patch)
            self.assertEqual(self.notices(rows),[])
            self.assertEqual(support.ct_state(rows)['streak'],0)
        h[-1]['decision_timing_interrupted']=True
        self.assertEqual([r['id'] for r in self.notices(h)],['TIME_CT_SHORT'])
    def test_ct_must_be_the_immediately_preceding_completed_turn(self):
        self.s['turn']=8
        self.assertEqual(self.notices(self.history([10,10,10,6,6,6])),[])

if __name__=='__main__':unittest.main()
