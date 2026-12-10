from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, ProxyHandler, build_opener
import json

from warmhold.http import LocalServer
from warmhold.workbench import benchmark, demonstration
from support import DeskCase, row


class TestHTTP(DeskCase):
    def setUp(self):
        super().setUp()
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

    def request(self, relative, body=None, headers=None):
        wire = None if body is None else json.dumps(body).encode()
        outgoing = Request(self.url + relative, data=wire, headers=headers or {'Content-Type': 'application/json'})
        try:
            with self.client.open(outgoing, timeout=2) as response:
                return response.status, json.load(response)
        except HTTPError as response:
            with response:
                return response.code, json.load(response)

    def test_health_and_routes(self):
        self.assertEqual(self.request('/healthz')[1]['status'], 'ok')
        capabilities = self.request('/routes')[1]
        self.assertIn('/report', capabilities['GET'])
        self.assertIn('/ready', capabilities['POST'])

    def test_upload_freeze_and_review_via_http(self):
        upload = {'name': 'morning', 'body': [row('one', 4), row('two', 7, 'watch-stop')]}
        self.assertEqual(self.request('/observations', upload)[0], 200)
        self.assertEqual(self.request('/seal', {'name': 'morning'})[0], 200)
        self.assertEqual(self.request('/report?name=morning')[1]['ready_estimate'], '1/2')

    def test_invalid_request_and_missing_routes_have_correct_status(self):
        self.assertEqual(self.request('/report')[0], 400)
        self.assertEqual(self.request('/report?name=morning&name=again')[0], 400)
        self.assertEqual(self.request('/seal', [], {'Content-Type': 'text/plain'})[0], 400)
        self.assertEqual(self.request('/report?name=absent')[0], 404)

    def test_request_can_consume_actual_loaded_model(self):
        active = self.launch()
        self.ready(active)
        self.assertEqual(self.request('/mount', {'name': 'receipt'})[0], 200)
        result = self.request('/invoke', {'job': 'vision', 'values': [2, 4]})[1]
        self.assertEqual(result['output']['value'], '9/4')
        self.assertEqual(self.request('/route?job=vision')[1]['attempt'], 'try-1')

    def test_workbench_uses_real_local_transactions_and_measures(self):
        self.assertEqual(demonstration()['prediction']['attempt'], 'try-2')
        measured = benchmark(2)
        self.assertGreater(measured['p95_ms'], 0)
        self.assertGreater(measured['samples_per_second'], 0)
        self.assertGreater(measured['peak_bytes'], 0)
