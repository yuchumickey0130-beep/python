"""Live storage smoke test with isolated synthetic profiles, never participant data.

Creates a clearly named qa-* study. Retain its synthetic audit rows separately
from research observations; this script never deletes data or changes grants.
"""
import argparse
import copy
import json
import secrets
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import parse_qs,quote,urlsplit

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
extra=ROOT/'tmp/followup_dependencies'
if extra.exists():sys.path.insert(0,str(extra))
from engine import Experiment
from runtime_config import read_support_rules
from storage import _pools


def run(credentials,output):
    import psycopg
    c=json.loads(Path(credentials).read_text(encoding='utf-8'))
    url='postgresql://'+quote(c['pooler_user'],safe='')+':'+quote(c['password'],safe='')+'@'+c['pooler_host']+':'+str(c['pooler_port'])+'/postgres?sslmode=require'
    profiles=[dict(id=f'QA{i:02}',aliases=[f'QA{i:02}'],ct_median=5,
        prediction=dict(model='synthetic-constant',intercept=.6,beta={}),
        bot_prediction=dict(model='synthetic-constant',intercept=.6,beta={}),
        early_probabilities=[.7,.7,.7],trait_candidates=[]) for i in range(15)]
    bundle=dict(version='SYNTHETIC-QA',profiles=profiles,aliases={p['id']:p['id'] for p in profiles})
    with tempfile.TemporaryDirectory() as folder:
        local=Experiment(Path(folder)/'synthetic.sqlite3',profile_bundle=bundle,support_rules=read_support_rules())
        local.create_followup_study(now=0)
        with local.connection() as db:
            config=json.loads(db.execute('SELECT config FROM followup_studies').fetchone()[0])
    study='qa-followup-'+secrets.token_hex(8)
    config.update(id=study,is_test=True)
    engine=Experiment(url)
    with engine.connection() as db:
        db.execute('INSERT INTO followup_studies(id,created,config) VALUES(?,?,?)',(study,time.time(),json.dumps(config)))
    invite=engine.followup_invitations(study)['invitations'][0]
    args={k:v[0] for k,v in parse_qs(urlsplit(invite['relative_url']).query).items()}
    result=engine.start_followup(study,args['invite'],'QA00',True,now=0)
    code,token=result['code'],result['token']
    settings=dict(goal='最大罰金',target=0,budget=500,main={'key':'なし'},secondary={'key':'なし'})
    engine.save_setup(code,token,'primary',dict(settings=settings),now=0)
    engine.save_setup(code,token,'profile',dict(traits={},secondary={'key':'なし'}),now=0)
    for game in range(1,4):
        for turn in range(1,12):
            view=engine.view(code,token,now=0)
            start=view['deadline']-60
            if game==1 and turn==4:
                engine.tentative(code,token,game,turn,'main',0,2,now=start+2)
                engine.presence(code,token,pause=True,now=start+3)
                # A new engine reads the committed state from a different connection.
                engine=Experiment(url)
                paused=engine.view(code,token,now=start+100)
                assert (paused['phase'],paused['tentative_choice'])==('paused',0)
                engine.presence(code,token,resume=True,now=start+100)
                view=engine.view(code,token,now=start+100)
                start=view['deadline']-60
                assert view['tentative_choice']==0
            engine.tentative(code,token,game,turn,'main',turn%2,4,now=start+4)
            engine.submit(code,token,game,turn,'main',turn%2,5,now=start+5)
            engine.confirm_result(code,token,game,turn,'main',2,now=start+7)
            deadline=engine.view(code,token,now=start+7)['deadline']
            engine.tick(now=deadline)
        view=engine.view(code,token,now=deadline)
        assert view['phase']==('break' if game<3 else 'followup_games_finished')
        print('PostgreSQL synthetic game completed:',game,flush=True)
        if game<3:
            engine.ready(code,token,now=deadline+1)
            engine.tick(now=deadline+120)
            engine.save_setup(code,token,'game',dict(settings=settings),now=deadline+121)
    with engine.connection() as db:
        row=db.execute('SELECT session_id FROM followup_enrolments WHERE study_id=? AND person_id=?',(study,'QA00')).fetchone()
    rows=engine.records(row[0])
    assert len(rows)==264
    assert all(r['profile_version']=='SYNTHETIC-QA' for r in rows)
    with engine.connection() as db:
        before_idle=db.execute('SELECT ctid::text FROM sessions WHERE code=?',(code,)).fetchone()[0]
    engine.tick(now=deadline+3600)
    with engine.connection() as db:
        after_idle=db.execute('SELECT ctid::text FROM sessions WHERE code=?',(code,)).fetchone()[0]
    assert before_idle==after_idle
    with psycopg.connect(url,connect_timeout=10,prepare_threshold=None) as db:
        result=db.execute("SELECT current_user,has_schema_privilege(current_user,'investment_private','CREATE'),has_table_privilege(current_user,'investment_private.logs','DELETE')").fetchone()
    report=dict(study_id=study,session_id=row[0],synthetic_only=True,rows=len(rows),games=3,
        interrupted_turn_resumed=True,phase=view['phase'],user=result[0],can_create=result[1],can_delete=result[2],
        production_profiles_used=False,questionnaire_created=False)
    report['finished_session_not_rewritten_by_idle_tick']=True
    Path(output).parent.mkdir(parents=True,exist_ok=True)
    Path(output).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False),flush=True)
    for pool in _pools.values():pool.close()


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--credentials',required=True);p.add_argument('--output',required=True)
    a=p.parse_args()
    try:run(a.credentials,a.output)
    except Exception as error:
        # Do not include connection strings or passwords in terminal output.
        print('Storage verification failed:',type(error).__name__,flush=True)
        raise SystemExit(1)
