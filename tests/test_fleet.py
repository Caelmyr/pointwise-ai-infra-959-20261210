from warmhold.fleet.contracts import Lease
from warmhold.fleet.service import release_attempt
from warmhold.vault.contracts import BadInput, StateConflict
from support import DeskCase


class TestFleet(DeskCase):
    def test_repeat_declaration_retains_epoch(self):
        self.launch()
        result = self.run_op('add-slot', {'name': 'copper', 'pool': 'surge', 'memory': 12})
        self.assertTrue(result['duplicate'])
        self.assertEqual(result['epoch'], 1)
        self.assertEqual(result['attempt'], 'try-1')
        with self.assertRaises(StateConflict):
            self.run_op('add-slot', {'name': 'copper', 'pool': 'regular', 'memory': 12})

    def test_census_reports_capacity_by_actual_state(self):
        self.launch()
        result = self.run_op('fleet')
        pools = {item['pool']: item for item in result['pools']}
        self.assertEqual(pools['surge']['occupied'], 1)
        self.assertEqual(pools['standby']['available_memory'], 12)
        self.assertEqual(self.run_op('fleet', pool='surge')['slots'][0]['attempt'], 'try-1')

    def test_release_requires_current_slot_epoch(self):
        self.launch()
        with self.assertRaises(StateConflict):
            with self.runtime.store.transaction(write=True) as desk:
                release_attempt(desk, Lease('copper', 2, 'try-1'))
        self.assertFalse(self.run_op('slot-history', 'copper')['slot']['available'])

    def test_candidate_selection_fits_minimum_memory(self):
        self.run_op('add-slot', dict(name='blue', pool='standby', memory=8))
        choice = self.run_op('suggest', 'standby', 7)
        self.assertEqual(choice['suggestion']['name'], 'blue')
        self.assertIsNone(self.run_op('suggest', 'standby', 1024)['suggestion'])
        with self.assertRaises(BadInput):
            self.run_op('suggest', 'fake', 8)

    def test_fit_report_distinguishes_size_from_occupancy(self):
        self.launch()
        rows = self.run_op('fit', 'standby', 8)
        self.assertEqual(rows['candidates'][0]['headroom'], 4)
        self.assertEqual(rows['excluded'], [{'slot': 'copper', 'reasons': ['pool', 'occupied']}])
        bigger = self.run_op('fit', 'standby', 32)
        self.assertEqual(len(bigger['candidates']), 0)
        self.assertEqual(bigger['excluded'][1]['reasons'], ['memory'])

    def test_archived_lease_and_reuse_have_distinct_epochs(self):
        self.seal()
        self.launch()
        handback = self.transfer()
        self.assertTrue(handback['released']['available'])
        self.launch('other', 'other-attempt', pages=0)
        periods = self.run_op('lease-history', 'copper')['history']
        self.assertEqual([row['epoch'] for row in periods], [1, 2])
        self.assertIsNotNone(periods[0]['released'])
        self.assertIsNone(periods[1]['released'])
