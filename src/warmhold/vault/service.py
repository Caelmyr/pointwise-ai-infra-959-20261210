"""Transactions, cell snapshots and the durable operations journal."""
from contextlib import contextmanager
from pathlib import Path
import json
import sqlite3

from .contracts import Absent, Change, integer, token
from .schema import create


class Store:
    def __init__(self, filename):
        self.path = Path(filename)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as connection:
            connection.execute('PRAGMA journal_mode=WAL')
            connection.execute('BEGIN IMMEDIATE')
            create(connection)
            connection.commit()

    @contextmanager
    def connect(self):
        connection = sqlite3.connect(self.path, timeout=4, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute('PRAGMA foreign_keys=ON')
        try:
            yield connection
        finally:
            connection.close()

    @contextmanager
    def transaction(self, write=False):
        with self.connect() as connection:
            if not write:
                connection.execute('PRAGMA query_only=ON')
            connection.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            try:
                yield Desk(connection)
                connection.commit()
            except BaseException:
                connection.rollback()
                raise


class Desk:
    def __init__(self, connection):
        self.connection = connection

    def sql(self, statement, bindings=()):
        return self.connection.execute(statement, bindings)

    def one(self, statement, bindings=(), missing=None):
        row = self.sql(statement, bindings).fetchone()
        if row is None:
            if missing is not None:
                raise Absent(missing)
            return None
        return dict(row)

    def all(self, statement, bindings=()):
        return [dict(row) for row in self.sql(statement, bindings)]

    def record(self, action, subject, payload):
        event = Change(action, subject, payload)
        return self.sql('INSERT INTO changes(action,subject,payload) VALUES(?,?,?)', event.as_record()).lastrowid

    def changes(self, subject=None, after=0, limit=50):
        integer(after, 'after', 0, 10**15)
        integer(limit, 'limit', 1, 200)
        if subject is None:
            rows = self.all('SELECT * FROM changes WHERE sequence>? ORDER BY sequence LIMIT ?', (after, limit))
        else:
            token(subject, 'subject')
            rows = self.all('SELECT * FROM changes WHERE subject=? AND sequence>? ORDER BY sequence LIMIT ?',
                            (subject, after, limit))
        for row in rows:
            row['payload'] = json.loads(row['payload'])
        return dict(after=after, cursor=rows[-1]['sequence'] if rows else after, entries=rows)

    def integrity(self):
        status = self.sql('PRAGMA quick_check').fetchone()[0]
        constraints = self.all('PRAGMA foreign_key_check')
        last = self.one('SELECT count(*) AS events,coalesce(max(sequence),0) AS latest FROM changes')
        return dict(status=status, foreign_key_violations=constraints, **last)
