"""Temporary local Streamlit fixture with synthetic credentials/data only."""
import os,socket,sys,tempfile
from pathlib import Path

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE/'tools'/'streamlit-python'))
os.environ['EXPERIMENT_ADMIN_PASSWORD']='synthetic-streamlit-only'
with tempfile.TemporaryDirectory(prefix='streamlit-browser-qa-') as folder:
    os.environ['EXPERIMENT_STREAMLIT_DB_PATH']=str(Path(folder)/'synthetic.sqlite3')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    print('QA_STREAMLIT_URL=http://127.0.0.1:'+str(port),flush=True)
    from streamlit import config
    from streamlit.web import bootstrap
    for key,value in {'global.developmentMode':False,'server.port':port,
                      'server.address':'127.0.0.1','server.headless':True,
                      'browser.gatherUsageStats':False,'logger.level':'error',
                      'server.fileWatcherType':'none'}.items():
        config.set_option(key,value)
    bootstrap.run(str(HERE/'streamlit_app.py'),False,[],{})
