"""Synthetic-only coverage for external surveys, restart gates and no-fine rules."""
import csv,io,json,tempfile,unittest
from pathlib import Path
from urllib.parse import parse_qs,urlsplit
from engine import Experiment,hypothetical_settlement
from external_forms import prefilled_link,load_config
from runtime_config import read_support_rules
from test_followup import bundle


def forms():
    return dict(post_game=dict(url='https://docs.google.com/forms/d/e/SYNTHETIC/viewform',participant_field='entry.1',game_field='entry.2',session_field='entry.3'),
                final=dict(url='https://docs.google.com/forms/d/e/SYNTHETIC-FINAL/viewform',participant_field='entry.1',session_field='entry.3'))


class ExternalSurveyTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'synthetic.sqlite3'
        b=bundle();b['profiles'][0]['training_fine_enabled']=False
        self.engine=Experiment(self.path,profile_bundle=b,support_rules=read_support_rules(),external_forms={})
        self.engine.create_followup_study(now=0)
        with self.engine.study('support-20270115') as (_,c):c['practice_turns']=0  # Existing saved game.
        x=self.engine.start_common_followup('QA00',True,now=0);self.code=x['code'];self.token=x['token']
    def tearDown(self):self.tmp.cleanup()
    def enter(self,now=0):
        setting=dict(goal='固定しない',target=0,budget=0,main={'key':'なし'},secondary={'key':'なし'})
        view=self.engine.view(self.code,self.token,now=now)
        self.engine.save_setup(self.code,self.token,'primary' if view['phase']=='setup_primary' else 'game',dict(settings=setting),now=now)
        if view['phase']=='setup_primary':self.engine.save_setup(self.code,self.token,'profile',dict(traits={'N':'合う'},secondary={'key':'なし'}),now=now)
    def finish_game(self):
        for _ in range(12):
            v=self.engine.view(self.code,self.token,now=0);start=v['deadline']-60
            self.engine.tentative(self.code,self.token,v['game'],v['turn'],'main',1,2,now=start+2)
            self.engine.submit(self.code,self.token,v['game'],v['turn'],'main',1,5,now=start+5)
            self.engine.confirm_result(self.code,self.token,v['game'],v['turn'],'main',2,now=start+7)
            end=start+7
        self.assertEqual(self.engine.view(self.code,self.token,now=end)['phase'],'game_summary')
        self.engine.leave_game_summary(self.code,self.token,v['game'],now=end)
        return end
    def test_prefilled_links_use_known_fields_and_never_allow_another_host(self):
        url=prefilled_link(forms(),'post_game','QA00',2,'SYNTHETIC-CODE')
        values=parse_qs(urlsplit(url).query)
        self.assertEqual([values[f'entry.{i}'][0] for i in (1,2,3)],['QA00','2','SYNTHETIC-CODE'])
        for bad in ['http://docs.google.com/forms/d/e/x/viewform','https://docs.google.com.evil.test/forms/d/e/x/viewform','https://docs.google.com/forms/d/e/x/edit']:
            config=forms();config['post_game']['url']=bad
            self.assertIsNone(prefilled_link(config,'post_game','QA00',1,'QA'))
        self.assertIsNone(prefilled_link({},'post_game','QA00',1,'QA'))
    def test_pasted_url_cannot_prefill_quality_or_rating_answers(self):
        config=forms();config['post_game']['url']+='?entry.99=7&entry.88=2&entry.1=OTHER&draftResponse=OLD'
        values=parse_qs(urlsplit(prefilled_link(config,'post_game','QA00',2,'QA-RUN')).query)
        self.assertEqual(values,{'usp':['pp_url'],'entry.1':['QA00'],'entry.2':['2'],'entry.3':['QA-RUN']})
    def test_csv_run_code_matches_form_and_legacy_export_does_not_rewrite_logs(self):
        self.enter()
        self.engine.tentative(self.code,self.token,1,1,'main',1,2,now=2)
        self.engine.submit(self.code,self.token,1,1,'main',1,5,now=5)
        with self.engine.transaction(self.code) as (db,s):
            sid=s['id'];human=next(p for p in s['players'] if not p['bot'])
            row=db.execute('SELECT record FROM logs WHERE session_id=? AND player_id=?',(sid,human['id'])).fetchone()
            record=json.loads(row[0]);self.assertEqual(record.pop('session_code'),self.code)
            db.execute('UPDATE logs SET record=? WHERE session_id=? AND player_id=?',(json.dumps(record),sid,human['id']))
        before=self.engine.records(sid)
        exported=list(csv.DictReader(io.StringIO(self.engine.export_csv(sid).decode('utf-8-sig'))))
        self.assertTrue(exported);self.assertTrue(all(r['session_code']==self.code for r in exported))
        link=parse_qs(urlsplit(prefilled_link(forms(),'post_game','QA00',1,self.code)).query)
        self.assertEqual(link['entry.3'][0],exported[0]['session_code'])
        self.assertEqual(self.engine.records(sid),before)
    def test_no_fine_profile_rejects_budget_goal_and_has_no_fine_settlement(self):
        v=self.engine.view(self.code,self.token,now=0)
        self.assertFalse(v['fine_enabled']);self.assertEqual(v['settlement_rule'],'rank-reward-no-fine-20261228')
        for rank in range(4,9):
            z=hypothetical_settlement(v['settlement_rule'],rank,11)
            self.assertEqual((z['kind'],z['amount_yen']),('none',0))
        with self.assertRaises(ValueError):
            self.engine.save_setup(self.code,self.token,'primary',dict(settings=dict(goal='最大罰金',budget=100,target=0,main={'key':'なし'},secondary={'key':'なし'})),now=0)
        fine=self.engine.start_common_followup('QA01',True,now=0)
        self.assertTrue(self.engine.view(fine['code'],fine['token'])['fine_enabled'])
    def test_missing_form_blocks_production_even_after_rest_and_restart(self):
        self.enter();end=self.finish_game()
        v=self.engine.view(self.code,self.token,now=end)
        self.assertEqual(v['phase'],'break');self.assertIsNone(v['external_surveys']['post_game_url'])
        with self.assertRaises(ValueError):self.engine.ready(self.code,self.token,now=end+120)
        with self.assertRaises(ValueError):self.engine.acknowledge_external_survey(self.code,self.token,'post_game',now=end+120)
        self.engine.tick(now=end+1000)
        reopened=Experiment(self.path,external_forms=forms())
        self.assertEqual(reopened.view(self.code,self.token,now=end+1000)['phase'],'break')
        reopened.acknowledge_external_survey(self.code,self.token,'post_game',now=end+1001)
        reopened.ready(self.code,self.token,now=end+1002)
        self.assertEqual(reopened.view(self.code,self.token)['phase'],'decision')
        with reopened.transaction(self.code) as (_,s):self.assertEqual(s['survey_acknowledgements']['game:1']['status'],'self_reported')
    def test_three_game_forms_and_final_confirmation_are_separate(self):
        self.engine.external_forms=forms();self.enter()
        for game in range(1,4):
            end=self.finish_game()
            self.engine.acknowledge_external_survey(self.code,self.token,'post_game',now=end+1)
            if game<3:
                self.engine.ready(self.code,self.token,now=end+120)
        v=self.engine.view(self.code,self.token)
        self.assertEqual(v['questionnaire_status'],'external_pending')
        self.assertTrue(v['external_surveys']['post_game_confirmed']);self.assertFalse(v['external_surveys']['final_confirmed'])
        self.assertEqual(len(v['support_review']),3)
        self.engine.acknowledge_external_survey(self.code,self.token,'final',now=end+2)
        v=self.engine.view(self.code,self.token)
        self.assertEqual(v['questionnaire_status'],'external_self_reported')
        self.assertTrue(v['external_surveys']['final_confirmed'])
        rows=self.engine.records(self.engine.sessions()[0]['id'])
        self.assertEqual(len(rows),288)
        self.assertTrue(all(r['condition']=='normal' and r['fine_enabled'] is False for r in rows))
        self.assertTrue(all(not any(m['id'].startswith('BUDGET_') for m in r['support_messages']) for r in rows))
        self.assertEqual(self.engine.sessions()[0]['rows'],288)
    def test_only_synthetic_sessions_can_bypass_unconfigured_forms(self):
        self.enter();end=self.finish_game()
        with self.engine.transaction(self.code) as (_,s):s['is_test']=True
        self.engine.acknowledge_external_survey(self.code,self.token,'post_game',now=end+1)
        self.engine.ready(self.code,self.token,now=end+120)
        with self.engine.transaction(self.code) as (_,s):self.assertEqual(s['survey_acknowledgements']['game:1']['status'],'test_bypass')

    def test_game_specific_forms_keep_identifiers_separate_from_evaluation_answers(self):
        config=load_config();seen=set()
        for game in (1,2,3):
            url=prefilled_link(config,'post_game','QA-ID',game,'QA-SESSION')
            fields=parse_qs(urlsplit(url).query)
            expected=config['post_game']['games'][str(game)]
            self.assertEqual(fields,{expected['participant_field']:['QA-ID'],expected['game_field']:[str(game)],expected['session_field']:['QA-SESSION'],'usp':['pp_url']})
            seen.add(urlsplit(url).path)
        self.assertEqual(len(seen),3)
        self.assertIsNone(prefilled_link(config,'post_game','QA',4,'QA'))
        missing=forms();missing['post_game']['session_field']=''
        self.assertIsNone(prefilled_link(missing,'post_game','QA',1,'QA'))

    def test_guides_follow_experience_order_and_conditions_survive_restart(self):
        self.engine.external_forms=load_config();self.enter()
        before=self.engine.sessions()[0]['support_intensity_order']
        for game,name in enumerate(('はじめ','まなか','しゅう'),1):
            v=self.engine.view(self.code,self.token,now=0)
            self.assertEqual(v['support_guide'],dict(name=name,game=game))
            self.assertNotIn('support_condition_name',v)
            end=self.finish_game();v=self.engine.view(self.code,self.token,now=end)
            query=parse_qs(urlsplit(v['external_surveys']['post_game_url']).query)
            self.assertEqual(query['entry.1732295985'],[str(game)])
            self.assertEqual(query['entry.1459979700'],[self.code])
            reopened=Experiment(self.path,external_forms=load_config())
            self.assertEqual(reopened.sessions()[0]['support_intensity_order'],before)
            self.assertEqual(reopened.view(self.code,self.token,now=end)['support_guide']['name'],name)
            self.engine.acknowledge_external_survey(self.code,self.token,'post_game',now=end+1)
            if game<3:self.engine.ready(self.code,self.token,now=end+2)
        final=self.engine.view(self.code,self.token,now=end+3)
        self.assertEqual([g['guide']['name'] for g in final['support_review']],['はじめ','まなか','しゅう'])
        self.assertTrue(final['external_surveys']['final_url'])
        human=[r for r in self.engine.records(self.engine.sessions()[0]['id']) if not r['is_bot']]
        self.assertEqual({r['support_guide'] for r in human},{'はじめ','まなか','しゅう'})
        self.assertEqual(len({r['support_condition_name'] for r in human}),3)

    def test_configured_form_test_bypass_is_explicit_and_never_allowed_for_production(self):
        self.engine.external_forms=forms();self.enter();end=self.finish_game()
        with self.assertRaises(ValueError):self.engine.acknowledge_external_survey(self.code,self.token,'post_game',now=end+1,bypass=True)
        with self.engine.transaction(self.code) as (_,s):s['is_test']=True
        self.engine.acknowledge_external_survey(self.code,self.token,'post_game',now=end+2,bypass=True)
        with self.engine.transaction(self.code) as (_,s):self.assertEqual(s['survey_acknowledgements']['game:1']['status'],'test_bypass')


if __name__=='__main__':unittest.main()
