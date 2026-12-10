"""Read the warmup dashboard, move a prewarm lease or operate the route desk."""
from argparse import ArgumentParser
import json
from pathlib import Path
import sys

from .http import LocalServer
from .operations import Runtime
from .vault.contracts import Absent, BadInput, StateConflict
from .workbench import benchmark, demonstration, fuzz


PORT = 20370
ONE_ARGUMENT = ('slot-history', 'build', 'probes', 'inventory', 'seal', 'report', 'job', 'show-handback',
                'receipt', 'receipts', 'mount', 'route', 'lease-history', 'export-observations',
                'signed-report', 'mount-history', 'build-receipts', 'queue-position', 'disposition',
                'receipt-disposition')
WITH_FILE = ('probe-batch', 'observer-checklist', 'review-schedule', 'invoke-batch', 'verify-probes',
             'check-snapshot', 'observer-gaps', 'verify-report', 'review-probe')
JSON_BODY = ('add-slot', 'add-build', 'open-window', 'launch', 'handback', 'dispatch', 'receive-ready',
             'triage', 'resolve')


def json_file(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def parser():
    root = ArgumentParser(prog='warmhold', description=__doc__)
    root.add_argument('--db', default='state/warmhold.sqlite')
    commands = root.add_subparsers(dest='op', required=True)
    for name in ('builds', 'windows', 'health', 'demo', 'verify-fleet'):
        commands.add_parser(name)
    for name in ONE_ARGUMENT:
        commands.add_parser(name).add_argument('item')
    for name in JSON_BODY:
        commands.add_parser(name).add_argument('file')
    for name in WITH_FILE:
        sub = commands.add_parser(name)
        sub.add_argument('item')
        sub.add_argument('file')
    commands.add_parser('fleet').add_argument('--pool')
    commands.add_parser('models').add_argument('--build')
    commands.add_parser('queue').add_argument('--all', action='store_true', dest='include_dispatched')
    upload = commands.add_parser('record')
    upload.add_argument('window')
    upload.add_argument('file')
    for name in ('suggest', 'fit'):
        placement = commands.add_parser(name)
        placement.add_argument('pool')
        placement.add_argument('memory', type=int)
    fit = commands.add_parser('cache-fit')
    fit.add_argument('name')
    fit.add_argument('memory', type=int)
    fit.add_argument('pages', type=int)
    span = commands.add_parser('span-report')
    span.add_argument('name')
    span.add_argument('lower', type=int)
    span.add_argument('upper', type=int)
    for name in ('compare-builds', 'compare-records', 'compare-receipts'):
        difference = commands.add_parser(name)
        difference.add_argument('before')
        difference.add_argument('after')
    observe = commands.add_parser('observations')
    observe.add_argument('name')
    observe.add_argument('--outcome')
    observe.add_argument('--after')
    observe.add_argument('--limit', type=int, default=100)
    at = commands.add_parser('at-age')
    at.add_argument('name')
    at.add_argument('age', type=int)
    compare = commands.add_parser('compare')
    compare.add_argument('left')
    compare.add_argument('right')
    diagnose = commands.add_parser('diagnose')
    diagnose.add_argument('name')
    diagnose.add_argument('--age', type=int, default=None)
    diagnosis_alias = commands.add_parser('diagnosis')
    diagnosis_alias.add_argument('name')
    diagnosis_alias.add_argument('--age', type=int, default=None)
    compare_diagnosis = commands.add_parser('compare-diagnosis')
    compare_diagnosis.add_argument('left')
    compare_diagnosis.add_argument('right')
    dispositions = commands.add_parser('dispositions')
    dispositions.add_argument('--attempt', default=None)
    receipt_dispositions = commands.add_parser('receipt-dispositions')
    receipt_dispositions.add_argument('--attempt', default=None)
    stages = commands.add_parser('progress')
    stages.add_argument('name')
    stages.add_argument('pages', type=int)
    invoke = commands.add_parser('invoke')
    invoke.add_argument('job')
    invoke.add_argument('vector')
    journal = commands.add_parser('changes')
    journal.add_argument('--subject')
    journal.add_argument('--after', type=int, default=0)
    journal.add_argument('--limit', type=int, default=50)
    daemon = commands.add_parser('serve')
    daemon.add_argument('--host', default='127.0.0.1')
    daemon.add_argument('--port', type=int, default=PORT)
    trial = commands.add_parser('fuzz')
    trial.add_argument('--seed', type=int, default=42)
    trial.add_argument('--cases', type=int, default=50)
    commands.add_parser('bench').add_argument('--repeat', type=int, default=6)
    return root


def execute(values):
    fields = vars(values).copy()
    op, path = fields.pop('op'), fields.pop('db')
    if op == 'demo':
        return demonstration()
    if op == 'bench':
        return benchmark(fields['repeat'])
    if op == 'fuzz':
        return fuzz(**fields)
    runtime = Runtime(path)
    if op == 'serve':
        with LocalServer((fields['host'], fields['port']), runtime) as server:
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                return None
    if op in ONE_ARGUMENT:
        return runtime.run(op, fields['item'])
    if op in WITH_FILE:
        return runtime.run(op, fields['item'], json_file(fields['file']))
    if op in JSON_BODY:
        return runtime.run(op, json_file(fields['file']))
    if op == 'record':
        return runtime.run(op, fields['window'], json_file(fields['file']))
    if op == 'invoke':
        return runtime.run(op, fields['job'], [part.strip() for part in fields['vector'].split(',')])
    return runtime.run(op, **fields)


def main():
    try:
        data = execute(parser().parse_args())
    except (Absent, BadInput, StateConflict, OSError, json.JSONDecodeError) as error:
        print(json.dumps({'error': str(error)}, ensure_ascii=False), file=sys.stderr)
        return 2
    if data is not None:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
