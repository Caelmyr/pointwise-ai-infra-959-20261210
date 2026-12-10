"""Receive immutable worker evidence and activate models from a selected report."""
import json

from ..artifacts.service import get as build_for
from ..artifacts.service import probe_batch
from ..vault.contracts import StateConflict, canonical, token
from .contracts import WorkerReport
from .router import apply, catalogue, check_worker, predict, predict_many, route


def received(desk, name):
    token(name, 'report')
    row = desk.one('SELECT phase,payload FROM reports WHERE name=?', (name,), missing=f'report {name} is absent')
    return dict(report=json.loads(row['payload']), phase=row['phase'])


def accept(desk, body):
    observation = WorkerReport.parse(body)
    prior = desk.one('SELECT phase,payload FROM reports WHERE name=?', (observation.id,))
    if prior is not None:
        if json.loads(prior['payload']) != observation.as_dict():
            raise StateConflict(f'report {observation.id} already represents another receipt')
        return dict(report=observation.as_dict(), phase=prior['phase'], duplicate=True)
    check_worker(desk, observation)
    desk.sql("INSERT INTO reports(name,attempt,phase,payload) VALUES(?,?,'received',?)",
             (observation.id, observation.attempt, canonical(observation.as_dict())))
    desk.record('worker-ready', observation.attempt, observation.as_dict())
    return dict(report=observation.as_dict(), phase='received', duplicate=False)


def mount(desk, name):
    row = received(desk, name)
    observation = WorkerReport.parse(row['report'])
    if row['phase'] == 'published':
        _, work = check_worker(desk, observation)
        current = route(desk, work['name'])
        if current.report != name:
            raise StateConflict('earlier publication has been superseded')
        return dict(**current.as_dict(), duplicate=True)
    result = apply(desk, observation)
    desk.sql("UPDATE reports SET phase='published' WHERE name=?", (name,))
    desk.record('model-mounted', result.job, result.as_dict())
    return dict(**result.as_dict(), duplicate=False)


def routing(desk, job):
    return route(desk, job).as_dict()


def invoke(desk, job, values):
    return predict(desk, job, values)


def receipts(desk, attempt):
    token(attempt, 'attempt')
    rows = desk.all('SELECT phase,payload FROM reports WHERE attempt=? ORDER BY rowid', (attempt,))
    return [dict(phase=row['phase'], **json.loads(row['payload'])) for row in rows]


def batch_invoke(desk, job, values):
    return predict_many(desk, job, values)


def routes(desk, build=None):
    return catalogue(desk, build)


def publication_history(desk, name):
    token(name, 'job')
    rows = desk.all("SELECT sequence,payload FROM changes WHERE action='model-mounted' AND subject=? ORDER BY sequence",
                    (name,))
    versions = [dict(sequence=row['sequence'], **json.loads(row['payload'])) for row in rows]
    current = route(desk, name).as_dict() if versions else None
    return dict(job=name, versions=versions, current=current)


def receipts_for_build(desk, build):
    registered = build_for(desk, build)
    rows = desk.all('SELECT r.phase,r.payload FROM reports r JOIN attempts a ON a.name=r.attempt '
                    'JOIN jobs j ON j.name=a.job WHERE j.build=? ORDER BY r.rowid', (registered.name,))
    evidence = [dict(phase=row['phase'], **json.loads(row['payload'])) for row in rows]
    issued = [row for row in evidence if row['phase'] == 'published']
    candidates = [row['id'] for row in evidence if row['phase'] == 'received']
    return dict(build=registered.name, digest=registered.digest, receipts=evidence,
                published=len(issued), awaiting_review=candidates)


def review_probe(desk, name, values):
    record = received(desk, name)
    observation = WorkerReport.parse(record['report'])
    _, work = check_worker(desk, observation)
    historical = probe_batch(desk, observation.build, values)
    return dict(report=name, attempt=observation.attempt, slot=observation.slot,
                epoch=observation.epoch, phase=record['phase'], job=work['name'], results=historical)


def compare_receipts(desk, before, after):
    a = received(desk, before)
    b = received(desk, after)
    left, right = a['report'], b['report']
    stable_fields = ('attempt', 'slot', 'epoch', 'build', 'digest', 'pages')
    differences = {field: [left[field], right[field]] for field in stable_fields if left[field] != right[field]}
    return dict(before=before, after=after, phases=[a['phase'], b['phase']], differences=differences,
                compatible_build=left['digest'] == right['digest'])
