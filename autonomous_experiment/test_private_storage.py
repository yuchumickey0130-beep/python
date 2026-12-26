"""Storage boundary checks without connecting to any production database."""
import unittest
from unittest.mock import MagicMock,patch
from engine import Experiment
from storage import Postgres
from webapp import ExperimentApp
from streamlit_bridge import dispatch_message
from server import start_scheduler


class PrivateStorageTests(unittest.TestCase):
    def test_queries_are_private_and_values_remain_bound(self):
        pool=MagicMock();connection=pool.getconn.return_value
        with patch('storage.connection_pool',return_value=pool):
            db=Postgres('postgresql://synthetic.invalid/test')
            text='bound data containing ? and sessions'
            db.execute('UPDATE sessions SET state=? WHERE code=?',(text,'QA'))
            connection.execute.assert_called_with(
                'UPDATE investment_private.sessions SET state=%s WHERE code=%s',(text,'QA'))
            db.execute('SELECT record FROM logs WHERE session_id=?',('QA',))
            connection.execute.assert_called_with('SELECT record FROM investment_private.logs WHERE session_id=%s',('QA',))
            db.execute('BEGIN IMMEDIATE')
            connection.execute.assert_called_with('BEGIN',())
            db.close();pool.putconn.assert_called_once_with(connection)

    def test_postgres_initialization_never_requests_create_privileges(self):
        db=MagicMock();db.execute.return_value.fetchone.return_value=None
        with patch('engine.Postgres',return_value=db):
            Experiment('postgresql://synthetic.invalid/test')
        db.executescript.assert_not_called()
        self.assertEqual(db.execute.call_args.args[0],
            'SELECT payload FROM preparation_bundles ORDER BY created DESC LIMIT 1')

    def test_cloud_invitation_creation_cannot_silently_use_temporary_storage(self):
        engine=MagicMock(database_url=None)
        app=ExperimentApp(engine,'synthetic-only-password',require_durable_followup=True)
        login=dispatch_message(app,dict(id='1',path='/api/admin/login',data={'password':'synthetic-only-password'}))
        response=dispatch_message(app,dict(id='2',path='/api/admin/followup/create',data={},token=login['body']['token']))
        self.assertEqual(response['status'],400)
        engine.create_followup_study.assert_not_called()

    def test_cloud_scheduler_works_without_event_read_permissions(self):
        engine=MagicMock();stop=MagicMock()
        stop.wait.side_effect=[False,True]
        with patch('server.PhaseChimes',side_effect=AssertionError('Cloud must not read the cue event stream')):
            worker=start_scheduler(engine,stop,enable_chimes=False)
            worker.join(timeout=2)
        self.assertFalse(worker.is_alive())
        engine.tick.assert_called_once_with()
        engine.connection.assert_not_called()


if __name__=='__main__':unittest.main()
