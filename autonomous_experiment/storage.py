"""Private PostgreSQL storage with the same parameterized SQL as local SQLite."""
import re
import atexit
import threading

_pools={}
_pool_lock=threading.Lock()
_tables='sessions|logs|events|followup_studies|followup_enrolments|preparation_bundles'


def connection_pool(url):
    with _pool_lock:
        if url not in _pools:
            from psycopg.rows import dict_row
            from psycopg_pool import ConnectionPool
            pool=ConnectionPool(url,kwargs=dict(connect_timeout=10,row_factory=dict_row,
                prepare_threshold=None,sslmode='require'),min_size=1,max_size=6,
                timeout=15,reconnect_timeout=15,open=False)
            pool.open()
            atexit.register(pool.close)
            _pools[url]=pool
        return _pools[url]


class Row(dict):
    def __getitem__(self,key):
        return list(self.values())[key] if isinstance(key,int) else super().__getitem__(key)


class Cursor:
    def __init__(self,cursor):self.cursor=cursor
    def fetchone(self):
        value=self.cursor.fetchone()
        return None if value is None else Row(value)
    def fetchall(self):return [Row(x) for x in self.cursor.fetchall()]
    def __iter__(self):
        for value in self.cursor:yield Row(value)


class Postgres:
    def __init__(self,url):
        self.pool=connection_pool(url)
        self.db=self.pool.getconn()
    @staticmethod
    def translate(sql):
        if sql.strip().upper()=='BEGIN IMMEDIATE':sql='BEGIN'
        # Qualify our fixed table names; do not rely on session settings in a pooler.
        sql=re.sub(r'\b(FROM|JOIN|INTO|UPDATE)\s+('+_tables+r')\b',
                   r'\1 investment_private.\2',sql,flags=re.IGNORECASE)
        # These are internal SQL statements; all data remain bound parameters.
        sql=sql.replace('?', '%s')
        return sql
    def execute(self,sql,params=()):
        return Cursor(self.db.execute(self.translate(sql),params))
    def executemany(self,sql,params):
        with self.db.cursor() as cursor:
            cursor.executemany(self.translate(sql),params)
    def executescript(self,sql):
        for statement in sql.split(';'):
            if statement.strip():self.execute(statement)
    def commit(self):self.db.commit()
    def rollback(self):self.db.rollback()
    def close(self):self.pool.putconn(self.db)


def is_postgres(target):
    return isinstance(target,str) and target.startswith(('postgres://','postgresql://'))


def safe_target(target):
    return 'PostgreSQL（非公開接続）' if is_postgres(target) else str(target)
