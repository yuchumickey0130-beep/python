"""Eight synthetic clients; use this on the intended host, never the real DB."""
import argparse,concurrent.futures,json,secrets,statistics,tempfile,threading,time,urllib.request
from pathlib import Path
from engine import Experiment
from server import make_server,start_scheduler


def request(base,path,body=None,token=''):
    data=None if body is None else json.dumps(body).encode()
    req=urllib.request.Request(base+path,data,{'Content-Type':'application/json','Authorization':'Bearer '+token})
    with urllib.request.urlopen(req,timeout=10) as response:
        return json.load(response)


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--browser-fixture',type=Path);args=parser.parse_args()
    args.out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='investment-load-qa-') as folder:
        engine=Experiment(Path(folder)/'synthetic.sqlite3');password=secrets.token_urlsafe(24)
        server=make_server(engine,password,port=0);stop=threading.Event();worker=start_scheduler(engine,stop)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        base=f'http://127.0.0.1:{server.server_port}'
        try:
            auth=request(base,'/api/admin/login',{'password':password})['token']
            code=request(base,'/api/admin/create',{'mode':'human'},auth)['code']
            clients=[request(base,'/api/join',{'code':code,'participant_label':f'LOAD{i+1}'})['token'] for i in range(8)]
            for token in clients:request(base,'/api/ready',{'code':code},token)
            request(base,'/api/admin/logout',{},auth)
            def client(token):
                latencies=[]
                for i in range(30):
                    start=time.perf_counter();state=request(base,'/api/state?code='+code,token=token)
                    latencies.append(1000*(time.perf_counter()-start));assert state['phase']=='decision'
                    if i==5:request(base,'/api/choice',dict(code=code,stage='practice',game=0,turn=1,choice=0,rt=.001),token)
                return latencies
            begin=time.perf_counter()
            with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
                samples=sum(list(pool.map(client,clients)),[])
            elapsed=time.perf_counter()-begin;ordered=sorted(samples)
            fresh=request(base,'/api/admin/login',{'password':password})['token']
            sessions=request(base,'/api/admin/sessions',token=fresh);assert len(sessions)==1
            report=dict(synthetic_only=True,clients=8,poll_requests=len(samples),choice_requests=8,
              elapsed_seconds=elapsed,median_ms=statistics.median(samples),p95_ms=ordered[int(.95*(len(ordered)-1))],
              max_ms=max(samples),all_requests_succeeded=True,admin_logged_out_during_load=True,
              note='Current machine/local HTTP only; not a benchmark of another notebook, WAN or screen rendering.')
            engine.stop(code,administrator=True)
            if args.browser_fixture:
                args.browser_fixture.parent.mkdir(parents=True,exist_ok=True)
                args.browser_fixture.write_text(json.dumps(dict(origin=base,password=password)),encoding='utf-8')
                print('Synthetic browser fixture: '+str(args.browser_fixture),flush=True)
                deadline=time.monotonic()+300;done=args.browser_fixture.with_suffix('.done')
                while time.monotonic()<deadline and not done.exists():time.sleep(.25)
                report['browser_signalled_done']=done.exists()
            args.out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
            print(json.dumps(report,ensure_ascii=False),flush=True)
        finally:
            stop.set();worker.join(timeout=2);server.shutdown();thread.join(timeout=2);server.server_close()


if __name__=='__main__':main()
