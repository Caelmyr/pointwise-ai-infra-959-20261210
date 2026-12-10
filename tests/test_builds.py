from warmhold.artifacts.service import get, make_snapshot, restore_snapshot
from warmhold.vault.contracts import BadInput, StateConflict
from support import BUILD, DeskCase


class TestBuilds(DeskCase):
    def test_numeric_manifest_has_canonical_digest(self):
        changed = BUILD | {'weights': ['2.00', '-0.5']}
        result = self.run_op('add-build', changed)
        self.assertTrue(result['duplicate'])
        self.assertEqual(self.model['digest'], result['digest'])
        self.assertEqual(result['weights'], ['2', '-1/2'])

    def test_manifest_conflict_preserves_artifact(self):
        with self.assertRaises(StateConflict):
            self.run_op('add-build', BUILD | {'intercept': 1})
        self.assertEqual(self.run_op('builds')[0]['intercept'], '1/4')

    def test_checkpoints_include_source_and_image_identity(self):
        with self.runtime.store.transaction() as desk:
            model = get(desk, 'vision-r4')
            snapshot = make_snapshot(model, 'try-1', 3)
        self.assertEqual(restore_snapshot(model, snapshot), 3)
        with self.assertRaises(StateConflict):
            restore_snapshot(model, snapshot | {'source': 'another'})
        with self.assertRaises(BadInput):
            restore_snapshot(model, {'pages': 3})

    def test_neutral_and_single_axis_probes_use_exact_models(self):
        probes = self.run_op('probes', 'vision-r4')
        self.assertEqual(probes['zero'], '1/4')
        self.assertEqual([row['deviation'] for row in probes['axes']], ['2', '-1/2'])

    def test_probes_compare_builds_and_reject_shape_errors(self):
        self.run_op('add-build', BUILD | {'name': 'rev5', 'weights': [3, 0], 'intercept': '-1/4'})
        compared = self.run_op('compare-builds', 'vision-r4', 'rev5')
        self.assertTrue(compared['compatible_input'])
        self.assertEqual(compared['weight_delta'], ['1', '1/2'])
        self.assertEqual(compared['intercept_delta'], '-1/2')
        valid = self.run_op('probe-batch', 'rev5', [[1, 2], [-1, 1]])
        self.assertEqual(valid['minimum'], '-13/4')
        self.assertEqual(valid['average'], '-1/4')
        with self.assertRaises(BadInput):
            self.run_op('probe-batch', 'rev5', [[1, 2], [1]])

    def test_forecasts_cache_page_and_memory_fit_independently(self):
        enough = self.run_op('cache-fit', 'vision-r4', 10, 5)
        self.assertTrue(enough['fits'])
        self.assertFalse(enough['compatible_cache_size'])
        missing = self.run_op('cache-fit', 'vision-r4', 7, 2)
        self.assertFalse(missing['fits'])
        self.assertEqual(missing['missing_pages'], 2)

    def test_probe_contract_reports_exact_errors_by_input(self):
        suite = [dict(values=[2, 4], expected='9/4'), dict(values=[0, 0], expected='1/2')]
        result = self.run_op('verify-probes', 'vision-r4', suite)
        self.assertEqual((result['passed'], result['failed']), (1, 1))
        self.assertEqual(result['cases'][1]['deviation'], '-1/4')
        with self.runtime.store.transaction() as desk:
            snapshot = make_snapshot(get(desk, 'vision-r4'), 'one', 3)
        checked = self.run_op('check-snapshot', 'vision-r4', snapshot)
        self.assertFalse(checked['complete'])
        self.assertEqual(checked['remaining'], 1)
