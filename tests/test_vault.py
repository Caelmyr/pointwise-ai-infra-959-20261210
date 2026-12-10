from concurrent.futures import ThreadPoolExecutor
import sqlite3

from warmhold.operations import Runtime
from warmhold.vault.contracts import BadInput, StateConflict, canonical, fingerprint
from warmhold.vault.service import Store
from support import DeskCase


class TestVault(DeskCase):
    def test_rollback_does_not_leave_change_record(self):
        with self.assertRaises(RuntimeError):
            with self.runtime.store.transaction(write=True) as transaction:
                transaction.record('note', 'copper', {'not': 'committed'})
                raise RuntimeError('stop')
        rows = self.run_op('changes', subject='copper')['entries']
        self.assertEqual([item['action'] for item in rows], ['slot-registered'])

    def test_separate_transactions_share_a_durable_cursor(self):
        self.launch()
        first = self.run_op('changes', limit=2)
        restarted = Runtime(self.db)
        second = restarted.run('changes', after=first['cursor'])
        sequence = [item['sequence'] for item in first['entries'] + second['entries']]
        self.assertEqual(sorted(set(sequence)), list(range(1, 7)))
        self.assertEqual(restarted.run('health')['status'], 'ok')

    def test_read_transaction_enforces_query_only(self):
        with self.runtime.store.transaction() as desk:
            with self.assertRaises(sqlite3.OperationalError):
                desk.record('invalid', 'copper', {'mutation': 'read'})

    def test_concurrent_journal_records_commit_distinct_rows(self):
        def write(number):
            with self.runtime.store.transaction(write=True) as desk:
                return desk.record('note', 'parallel', {'number': number})
        with ThreadPoolExecutor(max_workers=3) as workers:
            values = list(workers.map(write, range(9)))
        self.assertEqual(len(set(values)), 9)
        found = self.run_op('changes', subject='parallel')['entries']
        self.assertEqual({row['payload']['number'] for row in found}, set(range(9)))

    def test_wal_version_and_constraints_survive_reopen(self):
        with self.runtime.store.connect() as connection:
            self.assertEqual(connection.execute('PRAGMA journal_mode').fetchone()[0], 'wal')
            self.assertEqual(connection.execute('PRAGMA foreign_keys').fetchone()[0], 1)
            connection.execute('PRAGMA user_version=8')
        with self.assertRaises(StateConflict):
            Store(self.db)

    def test_canonical_digests_and_cursor_validation(self):
        self.assertEqual(canonical({'x': 0, 'a': 1}), '{"a":1,"x":0}')
        self.assertEqual(fingerprint({'x': 0, 'a': 1}), fingerprint({'a': 1, 'x': 0}))
        self.assertEqual(len(fingerprint([])), 64)
        for invalid in (0, 201, True):
            with self.subTest(invalid=invalid), self.assertRaises(BadInput):
                self.run_op('changes', limit=invalid)
