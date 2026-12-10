from warmhold.vault.contracts import BadInput, StateConflict
from support import DeskCase, row, window


class TestObservations(DeskCase):
    def test_attempt_age_recovers_each_clock_origin(self):
        first = row('first', 5, origin=10**16)
        second = row('second', 6, 'revoked', 0)
        self.run_op('record', 'morning', [first, second])
        report = self.run_op('at-age', 'morning', 5)
        self.assertEqual(report['records'], [dict(id='first', age=5, outcome='ready')])
        self.assertEqual(report['present'], 2)

    def test_replay_does_not_multiply_observations(self):
        example = row('one', 2, 'watch-stop')
        first = self.run_op('record', 'morning', [example, example])
        second = self.run_op('record', 'morning', [example])
        self.assertEqual(first['added'], ['one'])
        self.assertEqual(first['duplicates'], 1)
        self.assertEqual(second['duplicates'], 1)
        self.assertEqual(self.run_op('inventory', 'morning')['observations'], 1)

    def test_delivery_is_atomic_when_later_row_conflicts(self):
        self.run_op('record', 'morning', [row('one', 3)])
        with self.assertRaises(StateConflict):
            self.run_op('record', 'morning', [row('two', 3), row('one', 7)])
        self.assertEqual([r['id'] for r in self.run_op('observations', 'morning')['records']], ['one'])

    def test_sealed_window_accepts_only_identical_replay(self):
        self.seal()
        unchanged = self.run_op('record', 'morning', [row('past0', 2)])
        self.assertEqual(unchanged['duplicates'], 1)
        with self.assertRaises(StateConflict):
            self.run_op('record', 'morning', [row('unexpected', 7)])

    def test_conflicts_do_not_mix_windows(self):
        self.run_op('open-window', window('other'))
        self.run_op('record', 'morning', [row('common', 2)])
        self.run_op('record', 'other', [row('common', 7, 'revoked')])
        self.assertEqual(self.run_op('inventory', 'morning')['by_outcome']['ready'], 1)
        self.assertEqual(self.run_op('inventory', 'other')['by_outcome']['revoked'], 1)

    def test_browse_filters_with_unique_cursor_and_checks_ids(self):
        self.run_op('record', 'morning', [row('q', 5), row('a', 2), row('s', 8, 'revoked')])
        page = self.run_op('observations', 'morning', outcome='ready', limit=1)
        rest = self.run_op('observations', 'morning', outcome='ready', after=page['cursor'])
        self.assertEqual([v['id'] for v in rest['records']], ['q'])
        checklist = self.run_op('observer-checklist', 'morning', ['a', 'a', 'b'])
        self.assertEqual(checklist, dict(window='morning', expected=2, received=3, received_expected=['a'],
                                         missing=['b'], extra=['q', 's'], duplicate_expected=1))

    def test_rejects_backward_and_nonnumeric_clock(self):
        for bad in (row('one', 0), row('one', -1, origin=3), row('one', 2, 'oops'),
                    row('one', 2) | {'start': '0'}):
            with self.subTest(bad=bad), self.assertRaises(BadInput):
                self.run_op('record', 'morning', [bad])
        self.assertEqual(self.run_op('inventory', 'morning')['observations'], 0)

    def test_audit_compares_clocks_without_confusing_changed_outcomes(self):
        self.run_op('open-window', window('later'))
        self.run_op('record', 'morning', [row('a', 3), row('b', 6, 'revoked')])
        self.run_op('record', 'later', [row('a', 3, origin=88), row('b', 6, 'watch-stop'), row('c', 7)])
        compared = self.run_op('compare-records', 'morning', 'later')
        self.assertEqual(compared['shifted'], [dict(id='a', offset=88)])
        self.assertEqual(compared['only_after'], ['c'])
        self.assertEqual(compared['changed'][0]['before']['outcome'], 'revoked')
        gaps = self.run_op('observer-gaps', 'morning', ['a', 'b', 'c'])
        self.assertEqual(gaps['missing'], ['c'])
        self.assertEqual(gaps['received_outcomes'], {'a': 'ready', 'b': 'revoked'})
