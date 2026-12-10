"""Tests for the semantics-aware diagnosis and the triage disposition chain."""
import json
import tempfile
import unittest
from pathlib import Path

from warmhold.operations import Runtime
from warmhold.vault.contracts import StateConflict
from support import DeskCase, window

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / 'examples'


def example(name):
    return json.loads((EXAMPLES / name).read_text(encoding='utf-8'))


class TestSealedExampleWindows(unittest.TestCase):
    """The two shipped sealed windows reproduce the required contrast."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = Path(self.temp.name) / 'examples.sqlite'
        self.desk = Runtime(self.db)
        self.desk.run('add-slot', example('copper.json'))
        self.desk.run('add-slot', example('indigo.json'))
        self.model = self.desk.run('add-build', example('model.json'))
        for name in ('early', 'late'):
            self.desk.run('open-window', example(f'window-{name}.json'))
            self.desk.run('record', name, example(f'{name}.json'))
            self.desk.run('seal', name)

    def run_op(self, op, *args, **kwargs):
        return self.desk.run(op, *args, **kwargs)

    def test_late_passes_and_early_fails_at_age_four(self):
        late = self.run_op('diagnose', 'late')
        early = self.run_op('diagnose', 'early')
        self.assertEqual(late['status'], 'supported')
        self.assertEqual(late['age'], 4)
        self.assertEqual(late['observation_window']['adopted_age'], 4)
        self.assertEqual(late['threshold'], '3/10')
        self.assertEqual(late['estimate'], '1/3')
        self.assertTrue(late['threshold_met'])
        self.assertEqual(late['margin'], '1/30')
        self.assertEqual(late['disposition'], 'keep-cold-start')
        self.assertTrue(late['evidence']['pinned'])
        self.assertEqual(late['evidence']['digest'], late['window']['digest'])

        self.assertEqual(early['estimate'], '1/4')
        self.assertFalse(early['threshold_met'])
        self.assertEqual(early['margin'], '-1/20')
        self.assertEqual(early['disposition'], 'hand-back-slot')
        self.assertEqual(early['evidence_classes']['revoked_before_checkpoint'], 2)
        self.assertEqual(early['evidence_classes']['watch_stopped_before_checkpoint'], 0)
        self.assertEqual(late['evidence_classes']['watch_stopped_before_checkpoint'], 2)
        self.assertEqual(late['evidence_classes']['revoked_before_checkpoint'], 0)

        contrast = self.run_op('compare-diagnosis', 'early', 'late')['contrast']
        self.assertTrue(contrast['new_verdict_differs'])
        self.assertTrue(contrast['legacy_dashboard_equal'])
        self.assertEqual(contrast['legacy_estimates'], {'early': '1/3', 'late': '1/3'})
        self.assertEqual(contrast['dispositions'],
                         {'early': 'hand-back-slot', 'late': 'keep-cold-start'})

    def test_legacy_dashboard_keeps_looking_identical(self):
        self.assertEqual(self.run_op('report', 'early')['ready_estimate'], '1/3')
        self.assertEqual(self.run_op('report', 'late')['ready_estimate'], '1/3')
        compare = self.run_op('compare', 'early', 'late')
        self.assertEqual(compare['decisions'], {'early': True, 'late': True})

    def test_checkpoint_age_is_parameterised(self):
        at_two = self.run_op('diagnose', 'late', 2)
        self.assertEqual(at_two['estimate'], '0')
        self.assertFalse(at_two['threshold_met'])
        self.assertEqual(at_two['disposition'], 'hand-back-slot')


class TestDiagnosisInvariance(unittest.TestCase):
    """Clock origins, batch splits, ordering and replay cannot move the verdict."""

    def _verdict_core(self, runtime, name):
        verdict = runtime.run('diagnose', name)
        return {key: verdict[key] for key in (
            'status', 'estimate', 'threshold_met', 'disposition', 'margin',
            'evidence_classes', 'sample', 'bounds', 'pending_reasons')}

    def test_origin_shift_shuffle_split_and_replay_are_invariant(self):
        base = example('early.json')
        shifted = [dict(row, start=row['start'] + 10**12 + i * 10**9,
                        end=row['end'] + 10**12 + i * 10**9)
                   for i, row in enumerate(base)]
        self.assertLess(max(row['end'] for row in shifted), 10**17)

        with tempfile.TemporaryDirectory() as temp:
            db = Path(temp) / 'inv.sqlite'
            runtime = Runtime(db)
            runtime.run('open-window', example('window-early.json'))
            runtime.run('record', 'early', shifted)
            runtime.run('seal', 'early')
            original = self._verdict_core(runtime, 'early')

            runtime.run('open-window', dict(name='early-split', horizon=4,
                                            threshold='3/10', minimum=8))
            shuffled = list(reversed(shifted))
            # Split into uneven batches with duplicated rows and a full replay.
            chunks = [shuffled[0:3], shuffled[3:6], shuffled[6:8]]
            for index, chunk in enumerate(chunks):
                runtime.run('record', 'early-split', [*chunk, chunk[0]])
            runtime.run('record', 'early-split', shuffled)
            runtime.run('seal', 'early-split')
            split = self._verdict_core(runtime, 'early-split')
            self.assertEqual(split, original)

            # Complete identical re-delivery after sealing stays a replay.
            replay = runtime.run('record', 'early-split', shuffled)
            self.assertEqual(replay['added'], [])
            self.assertEqual(runtime.run('inventory', 'early-split')['observations'], 8)
            self.assertEqual(self._verdict_core(runtime, 'early-split'), original)

    def test_conflicting_return_never_overwrites_evidence(self):
        with tempfile.TemporaryDirectory() as temp:
            runtime = Runtime(Path(temp) / 'conflict.sqlite')
            runtime.run('open-window', window('morning', minimum=2))
            runtime.run('record', 'morning', [
                {'id': 'a', 'start': 0, 'end': 4, 'outcome': 'ready'}])
            with self.assertRaises(StateConflict):
                runtime.run('record', 'morning', [
                    {'id': 'a', 'start': 0, 'end': 4, 'outcome': 'revoked'}])
            verdict = runtime.run('diagnose', 'morning')
            self.assertEqual(verdict['evidence_classes']['ready_by_checkpoint'], 1)
            self.assertEqual(verdict['evidence_classes']['revoked_before_checkpoint'], 0)


class TestPendingProof(DeskCase):
    def test_insufficient_count_and_tracking_return_pending(self):
        self.run_op('open-window', window('thin', minimum=8))
        self.run_op('record', 'thin', [
            {'id': 'p1', 'start': 0, 'end': 2, 'outcome': 'watch-stop'},
            {'id': 'p2', 'start': 100, 'end': 101, 'outcome': 'revoked'}])
        verdict = self.run_op('diagnose', 'thin')
        self.assertEqual(verdict['status'], 'pending-proof')
        self.assertIsNone(verdict['estimate'])
        self.assertIsNone(verdict['threshold_met'])
        self.assertEqual(verdict['disposition'], 'await-evidence')
        self.assertTrue(verdict['pending_reasons'])

        # A pending triage must not move the live slot and must keep history.
        self.launch()
        result = self.run_op('triage', dict(
            id='thin-move', job='vision', window='thin', mode='transfer',
            next_attempt='try-2', destination='indigo'))
        self.assertEqual(result['action'], 'pending-proof')
        job = self.run_op('job', 'vision')
        self.assertEqual(job['job']['active'], 'try-1')
        self.assertEqual(self.run_op('slot-history', 'copper')['slot']['attempt'], 'try-1')
        self.assertEqual(self.run_op('inventory', 'thin')['observations'], 2)
        decisions = self.run_op('changes', subject='thin')['entries']
        self.assertTrue(any(e['action'] == 'triage-decision' for e in decisions))


class TestTriageChain(DeskCase):
    def test_passing_verdict_keeps_the_cold_start(self):
        self.seal()  # ready@2 + watch-stop@6 against horizon 4 -> 1/2 met
        self.launch()
        result = self.run_op('triage', dict(
            id='keep-move', job='vision', window='morning', mode='transfer',
            next_attempt='try-2', destination='indigo'))
        self.assertEqual(result['action'], 'keep-cold-start')
        self.assertTrue(result['diagnosis']['threshold_met'])
        job = self.run_op('job', 'vision')
        self.assertEqual(job['job']['active'], 'try-1')
        self.assertEqual(self.run_op('slot-history', 'copper')['slot']['attempt'], 'try-1')
        self.assertTrue(any(e['action'] == 'triage-decision'
                            for e in self.run_op('changes', subject='morning')['entries']))

    def test_failing_verdict_applies_the_transfer_along_existing_entry(self):
        rows = example('early.json')
        self.run_op('record', 'morning', rows)
        self.run_op('seal', 'morning')
        self.launch(pages=3)
        result = self.run_op('triage', dict(
            id='chain-transfer', job='vision', window='morning', mode='transfer',
            next_attempt='try-2', destination='indigo'))
        self.assertEqual(result['action'], 'hand-back-slot')
        self.assertFalse(result['diagnosis']['threshold_met'])
        handback = result['handback']
        self.assertTrue(handback['released']['available'])
        self.assertEqual(handback['replacement']['slot'], 'indigo')
        self.assertEqual(handback['replacement']['pages'], 3)
        self.assertEqual(handback['replacement']['parent'], 'try-1')
        saved = self.run_op('show-handback', 'chain-transfer')
        self.assertEqual(saved['request']['window'], 'morning')
        slots = {slot['name']: slot for slot in self.run_op('fleet')['slots']}
        self.assertTrue(slots['copper']['available'])
        self.assertEqual(slots['indigo']['attempt'], 'try-2')
