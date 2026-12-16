"""Streamlit entry point: public participants, Secrets-authenticated administrator."""
import atexit,os,sys,tempfile,threading
from pathlib import Path
import streamlit as st
import streamlit.components.v1 as components

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from engine import Experiment
from webapp import ExperimentApp
from server import start_scheduler
from streamlit_bridge import dispatch_message

st.set_page_config(page_title='反復投資実験',layout='centered')


@st.cache_resource
def runtime(password,db_path):
    engine=Experiment(db_path);engine.interrupt_running_after_restart()
    app=ExperimentApp(engine,password)
    stop=threading.Event();worker=start_scheduler(engine,stop)
    atexit.register(stop.set)
    folder=tempfile.TemporaryDirectory(prefix='investment-component-')
    html=(HERE/'index.html').read_text(encoding='utf-8')
    html=html.replace('<script>','<script src="streamlit_transport.js"></script>\n<script>',1)
    (Path(folder.name)/'index.html').write_text(html,encoding='utf-8')
    (Path(folder.name)/'streamlit_transport.js').write_bytes((HERE/'streamlit_transport.js').read_bytes())
    widget=components.declare_component('investment_runtime',path=folder.name)
    return dict(app=app,widget=widget,folder=folder,stop=stop,worker=worker)


password=os.environ.get('EXPERIMENT_ADMIN_PASSWORD','')
try:
    password=st.secrets.get('ADMIN_PASSWORD',password)
except FileNotFoundError:
    pass
if not isinstance(password,str) or len(password)<12:
    st.error('管理者パスワードをStreamlitのSecretsに設定してください。')
    st.code('ADMIN_PASSWORD = "12文字以上のパスワードを設定"',language='toml')
    st.stop()
db_path=os.environ.get('EXPERIMENT_STREAMLIT_DB_PATH',str(Path(tempfile.gettempdir())/'RepeatedInvestmentStreamlit'/'experiment.sqlite3'))
service=runtime(password,db_path)


@st.fragment
def experiment_screen():
    previous=st.session_state.get('experiment_bridge_response')
    receipt=st.session_state.get('experiment_bridge_receipt')
    message=service['widget'](response=previous,receipt=receipt,key='experiment_runtime',default=None)
    received=[message.get('id'),message.get('attempt')] if isinstance(message,dict) else None
    if received and received!=receipt:
        if message.get('id')!=(previous or {}).get('id'):
            st.session_state.experiment_bridge_response=dispatch_message(service['app'],message)
        st.session_state.experiment_bridge_receipt=received
        st.rerun(scope='fragment')


experiment_screen()
