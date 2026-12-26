"""Local browser fixture: synthetic setup, advice, and completed game screens."""
import json
import os
import tempfile
import threading
from pathlib import Path
from urllib.parse import parse_qs,urlsplit
from engine import Experiment
from runtime_config import read_support_rules
from server import make_server,start_scheduler
from test_followup import bundle


def main():
    profiles=bundle()
    for p in profiles['profiles']:p['prediction']['intercept']=-3
    settings=dict(goal='最大罰金',target=0,budget=100,
        main=dict(key='直前人数',threshold=0,operator='以上',action='非投資'),secondary={'key':'なし'})
    with tempfile.TemporaryDirectory(prefix='followup-browser-qa-') as folder:
        engine=Experiment(Path(folder)/'synthetic.sqlite3',profile_bundle=profiles,support_rules=read_support_rules())
        invites=engine.create_followup_study(now=0)['invitations']
        for index in (1,2):
            q=parse_qs(urlsplit(invites[index]['relative_url']).query)
            entry=engine.start_followup(q['study'][0],q['invite'][0],invites[index]['participant_id'],True,now=0)
            code,token=entry['code'],entry['token']
            engine.save_setup(code,token,'primary',dict(settings=settings),now=0)
            engine.save_setup(code,token,'profile',dict(traits={'N':'合う'},secondary={'key':'なし'}),now=0)
            total=4 if index==1 else 33
            for step in range(total):
                s=engine.view(code,token,now=0);start=s['deadline']-60
                engine.tentative(code,token,s['game'],s['turn'],'main',1,2,now=start+2)
                engine.submit(code,token,s['game'],s['turn'],'main',1,5,now=start+5)
                engine.confirm_result(code,token,s['game'],s['turn'],'main',2,now=start+7)
                end=engine.view(code,token,now=start+7)['deadline'];engine.tick(now=end)
                if index==2 and step in (10,21):
                    engine.ready(code,token,now=end+1);engine.tick(now=end+120)
                    engine.save_setup(code,token,'game',dict(settings=settings),now=end+121)
            if index==1:engine.presence(code,token,pause=True,now=end)
        server=make_server(engine,'synthetic-browser-only',port=0)
        stop=threading.Event();worker=start_scheduler(engine,stop)
        print(json.dumps(dict(pid=os.getpid(),base='http://127.0.0.1:'+str(server.server_port),
            screens=[dict(id=invites[i]['participant_id'],query=invites[i]['relative_url']) for i in range(3)])),flush=True)
        try:server.serve_forever()
        finally:stop.set();worker.join(timeout=2);server.server_close()


if __name__=='__main__':main()
