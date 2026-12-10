"""The single delivery boundary: a late ready receipt from a retired attempt."""
from threading import Thread
import json
from urllib.error import HTTPError
from urllib.request import Request, ProxyHandler, build_opener

from warmhold.http import LocalServer
from warmhold.operations import Runtime
from warmhold.vault.contracts import Absent, StateConflict
from support import DeskCase


class TestStaleReceiptBoundary(DeskCase):
    def test_late_try1_receipt_after_transfer_is_kept_but_never_published(self):
        self.seal()
        first = self.launch(pages=3)
        moved = self.transfer()
        replacement = moved['replacement']

        # The new attempt's legal receipt still publishes and serves.
        good = self.ready(replacement, 'try2-ready')
        self.assertEqual(good['disposition'], 'accepted')
        self.run_op('mount', 'try2-ready')
        score = self.run_op('invoke', 'vision', ['2', '4'])
        self.assertEqual(score['output']['value'], '9/4')
        self.assertEqual(score['attempt'], 'try-2')

        # The retired copper process补送 a fully valid try-1 ready receipt.
        late = self.ready(first, 'try1-late')
        self.assertEqual(late['phase'], 'quarantined')
        self.assertEqual(late['disposition'], 'quarantined-stale')
        self.assertFalse(late['publishable'])
        self.assertEqual(late['detail']['service_state']['attempt_phase'], 'retired')
        self.assertEqual(late['detail']['service_state']['job_active'], 'try-2')

        # The disposition survives a brand-new operator process.
        reopened = Runtime(self.db)
        disposition = reopened.run('disposition', 'try1-late')
        self.assertEqual(disposition['report']['attempt'], 'try-1')
        self.assertEqual(disposition['report']['slot'], 'copper')
        self.assertEqual(disposition['report']['epoch'], 1)
        self.assertEqual(disposition['report']['pages'], 4)
        self.assertEqual(disposition['reason'], 'stale-attempt-out-of-service')
        self.assertEqual(reopened.run('dispositions', attempt='try-1')['count'], 1)
        self.assertTrue(any(e['action'] == 'receipt-disposition'
                            for e in reopened.run('changes', subject='try-1')['entries']))

        # It never entered the publication table and cannot be mounted.
        self.assertEqual(self.run_op('receipts', 'try-1'), [])
        with self.assertRaises(Absent):
            self.run_op('mount', 'try1-late')

        # Routing is still the new attempt and the probe still returns 9/4.
        route = self.run_op('route', 'vision')
        self.assertEqual(route['attempt'], 'try-2')
        self.assertEqual(route['report'], 'try2-ready')
        self.assertEqual(self.run_op('invoke', 'vision', ['2', '4'])['output']['value'], '9/4')

        # Identical replay is idempotent; a conflict cannot overwrite evidence.
        replay = self.ready(first, 'try1-late')
        self.assertTrue(replay['duplicate'])
        with self.assertRaises(StateConflict):
            self.ready(first, 'try1-late', pages=3)
        self.assertEqual(self.run_op('disposition', 'try1-late')['report']['pages'], 4)

    def test_late_receipt_after_defer_is_quarantined_and_queue_intact(self):
        self.seal()
        first = self.launch()
        self.run_op('handback', dict(id='defer-move', job='vision', window='morning', mode='defer'))
        late = self.ready(first, 'try1-late-defer')
        self.assertEqual(late['disposition'], 'quarantined-stale')
        self.assertIsNone(self.run_op('queue')[0]['next'])
        self.assertEqual(self.run_op('job', 'vision')['job']['phase'], 'deferred')
        self.assertEqual(self.run_op('dispositions')['count'], 1)


class TestDiagnosisHttpWiring(DeskCase):
    def setUp(self):
        super().setUp()
        self.seal()
        self.server = LocalServer(('127.0.0.1', 0), self.runtime)
        self.thread = Thread(target=self.server.serve_forever, kwargs={'poll_interval': .01})
        self.thread.start()
        self.addCleanup(self.finish)
        self.client = build_opener(ProxyHandler({}))
        self.url = f'http://127.0.0.1:{self.server.server_port}'

    def finish(self):
        self.server.shutdown()
        self.thread.join(1)
        self.server.server_close()

    def request(self, relative, body=None):
        wire = None if body is None else json.dumps(body).encode()
        outgoing = Request(self.url + relative, data=wire,
                           headers={'Content-Type': 'application/json'})
        try:
            with self.client.open(outgoing, timeout=2) as response:
                return response.status, json.load(response)
        except HTTPError as response:
            with response:
                return response.code, json.load(response)

    def test_diagnose_compare_and_disposition_routes(self):
        status, verdict = self.request('/diagnose?name=morning')
        self.assertEqual(status, 200)
        self.assertEqual(verdict['estimate'], '1/2')
        self.assertTrue(verdict['threshold_met'])
        self.assertEqual(verdict['disposition'], 'keep-cold-start')

        status, compared = self.request('/compare-diagnosis?left=morning&right=morning')
        self.assertEqual(status, 200)
        self.assertFalse(compared['contrast']['new_verdict_differs'])

        # With the live attempt in place, a passing triage over HTTP keeps it.
        first = self.launch()
        status, triaged = self.request('/triage', dict(
            id='http-keep', job='vision', window='morning', mode='transfer',
            next_attempt='try-2', destination='indigo'))
        self.assertEqual(status, 200, triaged)
        self.assertEqual(triaged['action'], 'keep-cold-start')
        self.assertEqual(self.run_op('slot-history', 'copper')['slot']['attempt'], 'try-1')

        # Move for real over HTTP, then deliver the stale try-1 receipt over HTTP.
        status, moved = self.request('/handback', dict(
            id='http-move', job='vision', window='morning', mode='transfer',
            next_attempt='try-2', destination='indigo'))
        self.assertEqual(status, 200, moved)
        self.assertEqual(moved['replacement']['pages'], 3)
        stale = dict(id='http-try1-late', attempt='try-1', slot='copper',
                     epoch=first['epoch'], build=self.model['name'],
                     digest=self.model['digest'], pages=self.model['total_pages'])
        status, accepted = self.request('/ready', stale)
        self.assertEqual(status, 200, accepted)
        self.assertEqual(accepted['disposition'], 'quarantined-stale')
        status, record = self.request('/disposition?name=http-try1-late')
        self.assertEqual(status, 200)
        self.assertEqual(record['reason'], 'stale-attempt-out-of-service')
        status, listing = self.request('/dispositions?attempt=try-1')
        self.assertEqual(status, 200)
        self.assertEqual(listing['count'], 1)
        status, missing = self.request('/mount', {'name': 'http-try1-late'})
        self.assertEqual(status, 404)
