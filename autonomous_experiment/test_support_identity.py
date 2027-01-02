import itertools
import unittest
import support_identity as guides


class GuideIdentityTests(unittest.TestCase):
    def test_names_follow_game_number_for_every_counterbalanced_condition_order(self):
        for order in itertools.permutations('ABC'):
            s=dict(support_revision='synthetic',study_kind='support',support_intensity_order=order,
                   support_guide_names=list(guides.GUIDE_NAMES),support_guide_revision=guides.REVISION)
            for game,name in enumerate(guides.GUIDE_NAMES,1):
                self.assertEqual(guides.identity(s,game),dict(name=name,game=game))
                metadata=guides.research_identity(s,game)
                self.assertEqual(metadata['support_intensity'],order[game-1])
                self.assertEqual(metadata['support_condition_name'],guides.CONDITION_NAMES[order[game-1]])

    def test_collection_and_practice_do_not_receive_a_main_game_identity(self):
        for s in [dict(study_kind='collection',support_revision='synthetic',game=1),dict(game=1),dict(support_revision='synthetic',game=0)]:
            self.assertIsNone(guides.identity(s))

    def test_saved_name_mapping_is_used_after_later_code_changes(self):
        s=dict(support_revision='synthetic',game=2,support_guide_names=['saved1','saved2','saved3'])
        self.assertEqual(guides.identity(s)['name'],'saved2')


if __name__=='__main__':unittest.main()
