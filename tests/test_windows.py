from warmhold.vault.contracts import BadInput, StateConflict
from warmhold.workbench import fuzz
from support import DeskCase, row, window


class TestWindows(DeskCase):
    def test_ties_share_same_age_for_ready_and_observation_end(self):
        values = [row('a', 4), row('b', 4, 'watch-stop'), row('c', 8), row('d', 8, 'watch-stop')]
        self.run_op('record', 'morning', values)
        full = self.run_op('report', 'morning')
        self.assertEqual(full['curve'][0], dict(age=4, present=4, finished=1, endings=2, ready='1/4'))
        self.assertEqual(full['curve'][1]['ready'], '5/8')
        self.assertFalse(full['threshold_met'])

    def test_empty_and_unsupported_horizon_are_indeterminate(self):
        empty = self.run_op('report', 'morning')
        self.assertIsNone(empty['threshold_met'])
        self.assertIsNone(empty['completed_p95'])
        self.run_op('record', 'morning', [row('a', 2), row('b', 3)])
        output = self.run_op('report', 'morning')
        self.assertIsNone(output['ready_estimate'])
        self.assertEqual(output['completed_p95'], 3)

    def test_seal_is_order_independent_and_replays(self):
        samples = [row('z', 2), row('a', 7, 'watch-stop')]
        self.run_op('record', 'morning', list(reversed(samples)))
        first = self.run_op('seal', 'morning')
        self.run_op('record', 'morning', samples)
        repeated = self.run_op('seal', 'morning')
        self.assertTrue(repeated['duplicate'])
        self.assertEqual(first['digest'], repeated['digest'])
        self.assertEqual(self.run_op('signed-report', 'morning')['digest'], first['digest'])

    def test_window_config_time_threshold_and_minimum(self):
        example = window(threshold='0.30')
        self.assertTrue(self.run_op('open-window', example)['duplicate'])
        with self.assertRaises(StateConflict):
            self.run_op('open-window', window(minimum=5))
        with self.assertRaises(StateConflict):
            self.run_op('seal', 'morning')
        with self.assertRaises(BadInput):
            self.run_op('open-window', window(name='yes', threshold='0'))

    def test_schedule_exposes_deadlines_with_support(self):
        self.seal()
        details = self.run_op('review-schedule', 'morning', [7, 2, 2, 4])
        observed = details['reports']
        self.assertEqual([row['horizon'] for row in observed], [2, 4, 7])
        self.assertEqual(observed[0]['estimate'], '1/2')
        self.assertTrue(observed[1]['threshold_met'])
        self.assertIsNone(observed[2]['threshold_met'])

    def test_partition_trial_is_deterministic(self):
        self.assertEqual(fuzz(5814, 3), {'seed': 5814, 'cases': 3, 'status': 'ok'})

    def test_zero_completions_with_observed_rows_stays_defined(self):
        self.run_op('record', 'morning', [row('a', 4, 'watch-stop'), row('b', 6, 'revoked')])
        summary = self.run_op('report', 'morning')
        self.assertEqual(summary['ready_estimate'], '0')
        self.assertFalse(summary['threshold_met'])
        self.assertEqual(summary['endpoint_counts'], {'ready': 0, 'revoked': 1, 'watch-stop': 1})

    def test_verify_report_binds_readable_dashboard_to_sealed_evidence(self):
        self.seal()
        report = self.run_op('signed-report', 'morning')
        self.assertTrue(self.run_op('verify-report', 'morning', report)['verified'])
        broken = report | {'view': report['view'] | {'ready_estimate': '99/100'}}
        with self.assertRaises(StateConflict):
            self.run_op('verify-report', 'morning', broken)
