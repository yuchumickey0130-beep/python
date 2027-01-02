"""Streamlit entry point: public participants, Secrets-authenticated administrator."""
import atexit,os,sys,tempfile,threading
from pathlib import Path
import streamlit as st
import streamlit.components.v1 as components
from streamlit.errors import StreamlitAPIException

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from engine import Experiment
from webapp import ExperimentApp
from server import start_scheduler
from streamlit_bridge import dispatch_message
from runtime_config import read_support_rules,read_profile_bundle

st.set_page_config(page_title='反復投資実験',layout='centered')
APP_BUILD='asset-target-choices-visible-timer-fourth-margin-20270102.5'


@st.cache_resource
def runtime(password,db_path,profile_json=None,build=None):
    engine=Experiment(db_path,profile_bundle=read_profile_bundle(profile_json),support_rules=read_support_rules())
    engine.install_support_revision()
    engine.interrupt_running_after_restart()
    engine.install_support_content_revision()
    app=ExperimentApp(engine,password,require_durable_followup=True)
    # Cloud has no host speaker. Do not request event-reading privileges for cues.
    stop=threading.Event();worker=start_scheduler(engine,stop,enable_chimes=False)
    atexit.register(stop.set)
    folder=tempfile.TemporaryDirectory(prefix='investment-component-')
    html=(HERE/'index.html').read_text(encoding='utf-8')
    html=html.replace('<script>','<script src="streamlit_transport.js"></script>\n<script>',1)
    (Path(folder.name)/'index.html').write_text(html,encoding='utf-8')
    (Path(folder.name)/'streamlit_transport.js').write_bytes((HERE/'streamlit_transport.js').read_bytes())
    (Path(folder.name)/'followup_ui.js').write_bytes((HERE/'followup_ui.js').read_bytes())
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
db_path=os.environ.get('EXPERIMENT_DATABASE_URL',os.environ.get('EXPERIMENT_STREAMLIT_DB_PATH',str(Path(tempfile.gettempdir())/'RepeatedInvestmentStreamlit'/'experiment.sqlite3')))
profile_json=None
try:
    db_path=st.secrets.get('DATABASE_URL',db_path)
    profile_json=st.secrets.get('PROFILE_BUNDLE_JSON')
except FileNotFoundError:
    pass
try:
    service=runtime(password,db_path,profile_json,build=APP_BUILD)
except Exception:
    st.error('記録保存先に接続できません。研究担当者にお知らせください。データベースの接続設定を確認してください。')
    st.stop()


@st.fragment
def experiment_screen():
    previous=st.session_state.get('experiment_bridge_response')
    receipt=st.session_state.get('experiment_bridge_receipt')
    try:public_url=st.secrets.get('PUBLIC_APP_URL','https://kiyonoexperiment.streamlit.app/')
    except FileNotFoundError:public_url='https://kiyonoexperiment.streamlit.app/'
    message=service['widget'](response=previous,receipt=receipt,public_app_url=public_url,
        followup_study=st.query_params.get('study',''),followup_invite=st.query_params.get('invite',''),
        key='experiment_runtime',default=None)
    received=[message.get('id'),message.get('attempt')] if isinstance(message,dict) else None
    if received and received!=receipt:
        if message.get('id')!=(previous or {}).get('id'):
            st.session_state.experiment_bridge_response=dispatch_message(service['app'],message)
        st.session_state.experiment_bridge_receipt=received
        try:
            st.rerun(scope='fragment')
        except StreamlitAPIException:
            # On initial load / a full-app reload the component can still have
            # a message. Fragment-scoped reruns are forbidden in that context.
            # Receipt and response are already saved: the app rerun only
            # delivers the response and must not execute the request twice.
            st.rerun()


experiment_screen()
