"""Exercise the actual component handler on fragment and initial full-app runs."""
import ast
from pathlib import Path
from types import SimpleNamespace
import unittest


class State(dict):
    def __setattr__(self,name,value):self[name]=value


class ApiError(Exception):pass
class Rerun(BaseException):pass


class StreamlitRefreshTests(unittest.TestCase):
    def handler(self,full_run):
        tree=ast.parse(Path(__file__).with_name('streamlit_app.py').read_text(encoding='utf-8'))
        fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='experiment_screen')
        fn.decorator_list=[]
        self.calls=[];self.dispatches=[]
        self.message=dict(id='synthetic-request',attempt=1,path='/api/ready')
        def rerun(**kwargs):
            self.calls.append(kwargs)
            if full_run and kwargs.get('scope')=='fragment':raise ApiError('fragment rerun during full-app run')
            raise Rerun()
        st=SimpleNamespace(session_state=State(),secrets={},query_params={},
                           errors=SimpleNamespace(StreamlitAPIException=ApiError),rerun=rerun)
        def dispatch(app,message):
            self.dispatches.append(message['id'])
            return dict(id=message['id'],status=200,body={'ok':True})
        scope=dict(st=st,service={'app':None,'widget':lambda **kwargs:self.message},dispatch_message=dispatch,StreamlitAPIException=ApiError)
        exec(compile(ast.Module(body=[fn],type_ignores=[]),'actual_component_handler','exec'),scope)
        return scope['experiment_screen'],st

    def test_full_app_reload_delivers_response_without_executing_action_twice(self):
        handler,st=self.handler(full_run=True)
        with self.assertRaises(Rerun):handler()
        self.assertEqual(self.calls,[{'scope':'fragment'},{}])
        self.assertEqual(st.session_state['experiment_bridge_receipt'],['synthetic-request',1])
        self.assertEqual(st.session_state['experiment_bridge_response']['body'],{'ok':True})
        handler()
        self.assertEqual(self.dispatches,['synthetic-request'])
        self.message['attempt']=2
        with self.assertRaises(Rerun):handler()
        self.assertEqual(self.dispatches,['synthetic-request'])

    def test_normal_fragment_update_keeps_the_fast_rerun_path(self):
        handler,_=self.handler(full_run=False)
        with self.assertRaises(Rerun):handler()
        self.assertEqual(self.calls,[{'scope':'fragment'}])


if __name__=='__main__':unittest.main(verbosity=2)
