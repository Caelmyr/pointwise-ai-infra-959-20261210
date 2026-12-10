from concurrent.futures import ThreadPoolExecutor

from warmhold.operations import Runtime
from warmhold.vault.contracts import Absent, BadInput, StateConflict
from support import DeskCase


class TestScheduler(DeskCase):
    def test_manual_transfer_restores_pages_and_swaps_current_attempt(self):
        sealed = self.seal()
        self.launch()
        result = self.transfer()
        self.assertEqual(result['evidence'], sealed['digest'])
        self.assertEqual((result['released']['slot'], result['replacement']['slot']), ('copper', 'indigo'))
        self.assertEqual(result['replacement']['pages'], 3)
        self.assertEqual(result['replacement']['parent'], 'try-1')
        saved = Runtime(self.db).run('show-handback', 'move')
        self.assertEqual(saved['snapshot']['pages'], 3)
        self.assertEqual(self.run_op('job', 'vision')['attempts'][0]['phase'], 'retired')

    def test_deferral_frees_both_slots_and_queue_admission_starts_cold(self):
        self.seal()
        self.launch()
        result = self.run_op('handback', dict(id='defer', job='vision', window='morning', mode='defer'))
        self.assertIsNone(result['replacement'])
        self.assertEqual(len(self.run_op('queue')), 1)
        self.assertTrue(all(row['available'] for row in self.run_op('fleet')['slots']))
        dispatch = self.run_op('dispatch', dict(attempt='later', slot='indigo'))
        self.assertEqual(dispatch['attempt']['pages'], 0)
        self.assertEqual(dispatch['serial'], result['queue_serial'])
        self.assertEqual(self.run_op('queue', True)[0]['next'], 'later')
        with self.assertRaises(Absent):
            self.run_op('dispatch', dict(attempt='after', slot='indigo'))

    def test_transfer_rolls_back_release_if_destination_gets_occupied(self):
        self.seal()
        self.launch()
        self.launch('other', 'indigo-1', 'indigo')
        with self.assertRaises(StateConflict):
            self.transfer()
        self.assertEqual(self.run_op('job', 'vision')['job']['active'], 'try-1')
        self.assertEqual(self.run_op('slot-history', 'copper')['slot']['attempt'], 'try-1')
        with self.assertRaises(Absent):
            self.run_op('show-handback', 'move')

    def test_progress_cannot_rewind_or_mutate_a_retired_attempt(self):
        self.seal()
        self.launch(pages=2)
        self.assertEqual(self.run_op('progress', 'try-1', 3)['pages'], 3)
        with self.assertRaises(BadInput):
            self.run_op('progress', 'try-1', 2)
        self.transfer()
        with self.assertRaises(StateConflict):
            self.run_op('progress', 'try-1', 4)

    def test_unsealed_or_conflicting_handback_never_releases(self):
        self.launch()
        with self.assertRaises(StateConflict):
            self.transfer()
        self.seal()
        self.transfer()
        self.assertTrue(self.transfer()['duplicate'])
        with self.assertRaises(StateConflict):
            self.transfer(next_attempt='try-3')

    def test_parallel_placement_cannot_claim_same_physical_slots(self):
        def place(index):
            try:
                self.launch(job=f'worker-{index}', attempt=f'x-{index}')
            except StateConflict:
                return False
            return True
        with ThreadPoolExecutor(max_workers=4) as workers:
            placements = list(workers.map(place, range(7)))
        self.assertEqual(sum(placements), 1)
        slot = self.run_op('slot-history', 'copper')['slot']
        self.assertEqual(slot['epoch'], 1)

    def test_persisted_waiting_position_survives_a_new_operator_process(self):
        self.seal()
        self.launch()
        self.run_op('handback', dict(id='defer', job='vision', window='morning', mode='defer'))
        new = Runtime(self.db)
        waiting = new.run('queue-position', 'vision')
        self.assertEqual(waiting['position'], 1)
        self.assertEqual(waiting['required_memory'], 8)
        self.assertTrue(new.run('verify-fleet')['matching'])
