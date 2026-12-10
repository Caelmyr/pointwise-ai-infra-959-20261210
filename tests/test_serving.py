from warmhold.operations import Runtime
from warmhold.vault.contracts import Absent, BadInput, StateConflict
from support import DeskCase


class TestServing(DeskCase):
    def test_output_routed_to_a_durable_mounted_attempt(self):
        first = self.launch()
        self.ready(first)
        binding = self.run_op('mount', 'receipt')
        restarted = Runtime(self.db)
        score = restarted.run('invoke', 'vision', ['2', 4])
        self.assertEqual(binding['attempt'], 'try-1')
        self.assertEqual(score['report'], 'receipt')
        self.assertEqual(score['output']['value'], '9/4')
        self.assertEqual(restarted.run('job', 'vision')['job']['phase'], 'serving')

    def test_report_requires_correct_build_lease_and_completed_pages(self):
        state = self.launch()
        for variant in (dict(epoch=2), dict(slot='indigo'), dict(digest='0' * 64), dict(pages=3)):
            with self.subTest(variant=variant), self.assertRaises(StateConflict):
                self.ready(state, **variant)
        self.assertEqual(self.run_op('receipts', 'try-1'), [])
        with self.assertRaises(Absent):
            self.run_op('invoke', 'vision', [1, 1])

    def test_earlier_report_replay_preserves_newest_mount(self):
        attempt = self.launch()
        self.ready(attempt, 'first')
        self.run_op('mount', 'first')
        self.ready(attempt, 'second')
        self.run_op('mount', 'second')
        with self.assertRaises(StateConflict):
            self.run_op('mount', 'first')
        self.assertTrue(self.run_op('mount', 'second')['duplicate'])
        self.assertEqual(self.run_op('route', 'vision')['report'], 'second')

    def test_already_received_evidence_is_idempotent(self):
        state = self.launch()
        self.assertFalse(self.ready(state)['duplicate'])
        self.assertTrue(self.ready(state)['duplicate'])
        self.assertEqual(len(self.run_op('receipts', state['name'])), 1)
        self.assertEqual(self.run_op('receipt', 'receipt')['phase'], 'received')
        self.run_op('mount', 'receipt')
        self.assertEqual(self.run_op('receipt', 'receipt')['phase'], 'published')

    def test_new_attempt_publishes_the_moved_model_and_scores_batch(self):
        self.seal()
        self.launch()
        handback = self.transfer()
        self.ready(handback['replacement'], 'replacement')
        self.run_op('mount', 'replacement')
        output = self.run_op('invoke-batch', 'vision', [[2, 4], [0, 0]])
        self.assertEqual(output['slot'], 'indigo')
        self.assertEqual([row['value'] for row in output['output']['results']], ['9/4', '1/4'])
        self.assertEqual(self.run_op('models')['routes'][0]['current_occupant'], 'try-2')
        with self.assertRaises(BadInput):
            self.run_op('invoke', 'vision', [1])

    def test_mount_history_and_named_build_track_independent_worker_receipts(self):
        attempt = self.launch()
        self.ready(attempt, 'pending')
        self.ready(attempt, 'accepted')
        self.run_op('mount', 'accepted')
        directory = self.run_op('build-receipts', 'vision-r4')
        self.assertEqual(directory['published'], 1)
        self.assertEqual(len(directory['receipts']), 2)
        versions = self.run_op('mount-history', 'vision')
        self.assertEqual([row['report'] for row in versions['versions']], ['accepted'])
        self.assertEqual(versions['current']['report'], 'accepted')

    def test_historical_report_probe_does_not_select_a_new_mount(self):
        attempt = self.launch()
        self.ready(attempt, 'active-report')
        self.run_op('mount', 'active-report')
        self.ready(attempt, 'candidate-report')
        original = self.run_op('route', 'vision')
        probed = self.run_op('review-probe', 'candidate-report', [[2, 4]])
        self.assertEqual(probed['phase'], 'received')
        self.assertEqual(probed['results']['results'][0]['value'], '9/4')
        self.assertEqual(self.run_op('route', 'vision'), original)
        compared = self.run_op('compare-receipts', 'active-report', 'candidate-report')
        self.assertTrue(compared['compatible_build'])
        self.assertEqual(compared['phases'], ['published', 'received'])

    def test_model_inventory_filters_current_route_build(self):
        attempt = self.launch()
        self.ready(attempt)
        self.run_op('mount', 'receipt')
        self.assertEqual(self.run_op('models', build='vision-r4')['route_slots'], ['copper'])
        with self.assertRaises(Absent):
            self.run_op('models', build='unknown')
