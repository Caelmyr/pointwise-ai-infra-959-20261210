"""Local JSON interface for field reports and runtime operations."""
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit
import json

from .vault.contracts import Absent, BadInput, StateConflict, exact_keys


READS = {
    '/fleet': ('fleet', (), ('pool',)),
    '/report': ('report', ('name',), ()),
    '/inventory': ('inventory', ('name',), ()),
    '/job': ('job', ('name',), ()),
    '/route': ('route', ('job',), ()),
    '/models': ('models', (), ('build',)),
    '/queue': ('queue', (), ()),
    '/receipt': ('receipt', ('name',), ()),
    '/diagnose': ('diagnose', ('name',), ('age',)),
    '/diagnosis': ('diagnosis', ('name',), ('age',)),
    '/compare-diagnosis': ('compare-diagnosis', ('left', 'right'), ()),
    '/disposition': ('disposition', ('name',), ()),
    '/dispositions': ('dispositions', (), ('attempt',)),
    '/receipt-disposition': ('receipt-disposition', ('name',), ()),
    '/receipt-dispositions': ('receipt-dispositions', (), ('attempt',)),
}
WRITES = {
    '/slots': ('add-slot', None),
    '/builds': ('add-build', None),
    '/windows': ('open-window', None),
    '/observations': ('record', ('name', 'body')),
    '/seal': ('seal', ('name',)),
    '/launch': ('launch', None),
    '/handback': ('handback', None),
    '/triage': ('triage', None),
    '/resolve': ('resolve', None),
    '/dispatch': ('dispatch', None),
    '/ready': ('receive-ready', None),
    '/mount': ('mount', ('name',)),
    '/invoke-batch': ('invoke-batch', ('job', 'values')),
    '/invoke': ('invoke', ('job', 'values')),
}


class LocalServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, runtime):
        self.runtime = runtime
        super().__init__(address, Handler)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        return

    def send_json(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def dispatch(self, operation):
        try:
            data = operation()
        except BadInput as error:
            self.send_json(HTTPStatus.BAD_REQUEST, {'error': str(error)})
        except Absent as error:
            self.send_json(HTTPStatus.NOT_FOUND, {'error': str(error)})
        except StateConflict as error:
            self.send_json(HTTPStatus.CONFLICT, {'error': str(error)})
        else:
            self.send_json(HTTPStatus.OK, data)

    def get_route(self):
        url = urlsplit(self.path)
        if url.path == '/healthz':
            return self.server.runtime.run('health')
        if url.path == '/routes':
            return {'GET': ['/healthz', '/routes', *READS], 'POST': list(WRITES)}
        if url.path not in READS:
            raise Absent('route is absent')
        operation, keys, optional = READS[url.path]
        query = parse_qs(url.query, keep_blank_values=True)
        exact_keys(query, keys, optional)
        if any(len(items) != 1 for items in query.values()):
            raise BadInput('query fields must be supplied once')
        return self.server.runtime.run(operation, **{key: values[0] for key, values in query.items()})

    def read_post(self):
        if self.headers.get_content_type() != 'application/json':
            raise BadInput('send Content-Type application/json')
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 1 <= length <= 2_000_000:
                raise BadInput('JSON body must be between 1 and 2000000 bytes')
            return json.loads(self.rfile.read(length))
        except (UnicodeDecodeError, ValueError) as error:
            if isinstance(error, BadInput):
                raise
            raise BadInput('invalid JSON payload or length') from error

    def post_route(self):
        name = urlsplit(self.path).path
        if name not in WRITES:
            raise Absent('route is absent')
        operation, keys = WRITES[name]
        body = self.read_post()
        if keys is None:
            return self.server.runtime.run(operation, body)
        exact_keys(body, keys)
        return self.server.runtime.run(operation, *(body[key] for key in keys))

    def do_GET(self):
        self.dispatch(self.get_route)

    def do_POST(self):
        self.dispatch(self.post_route)
