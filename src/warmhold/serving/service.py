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


def attempt_in_service(process, work):
    """A receipt is routable only for the job's current active attempt."""
    return work['active'] == process.name and process.phase in ('warming', 'mounted')


def quarantine_stale_receipt(desk, observation, process, work):
    """Preserve a valid receipt whose attempt has left the service path.

    The receipt is kept in the durable disposition ledger (queryable after a
    restart) but is never inserted into ``reports`` and can never be mounted,
    so a late ready reply for a retired/handed-back attempt cannot restore a
    prediction route.
    """
    state = dict(attempt_phase=process.phase, job_phase=work['phase'],
                 job_active=work['active'], slot=process.slot, epoch=process.epoch)
    detail = dict(report=observation.as_dict(), reason='stale-attempt-out-of-service',
                  boundary='delivery-after-handback', service_state=state,
                  message=(f"attempt {process.name} is phase {process.phase} and is no "
                           f"longer the active attempt of job {work['name']} "
                           f"(active={work['active']}); receipt retained for audit but "
                           'excluded from publication and routing'))
    sequence = desk.record('receipt-disposition', observation.attempt, detail)
    desk.sql('INSERT INTO receipt_dispositions(report,attempt,reason,payload,detail,journal_sequence) '
             'VALUES(?,?,?,?,?,?)',
             (observation.id, observation.attempt, 'stale-attempt-out-of-service',
              canonical(observation.as_dict()), canonical(detail), sequence))
    return dict(report=observation.as_dict(), phase='quarantined', duplicate=False,
                disposition='quarantined-stale', publishable=False,
                reason='stale-attempt-out-of-service', detail=detail,
                decision_sequence=sequence)


def disposition_row(row):
    return dict(report=json.loads(row['payload']), attempt=row['attempt'], reason=row['reason'],
                detail=json.loads(row['detail']), journal_sequence=row['journal_sequence'])


def disposition(desk, name):
    token(name, 'disposition')
    row = desk.one('SELECT report,attempt,reason,payload,detail,journal_sequence '
                   'FROM receipt_dispositions WHERE report=?', (name,),
                   missing=f'receipt {name} has no retained disposition')
    return disposition_row(row)


def dispositions(desk, attempt=None):
    if attempt is not None:
        token(attempt, 'attempt')
        rows = desk.all('SELECT report,attempt,reason,payload,detail,journal_sequence '
                       'FROM receipt_dispositions WHERE attempt=? ORDER BY rowid', (attempt,))
    else:
        rows = desk.all('SELECT report,attempt,reason,payload,detail,journal_sequence '
                        'FROM receipt_dispositions ORDER BY rowid')
    return dict(dispositions=[disposition_row(row) for row in rows], count=len(rows))


def accept(desk, body):
    observation = WorkerReport.parse(body)
    prior = desk.one('SELECT phase,payload FROM reports WHERE name=?', (observation.id,))
    if prior is not None:
        if json.loads(prior['payload']) != observation.as_dict():
            raise StateConflict(f'report {observation.id} already represents another receipt')
        return dict(report=observation.as_dict(), phase=prior['phase'], duplicate=True,
                    disposition='accepted')
    kept = desk.one('SELECT payload FROM receipt_dispositions WHERE report=?', (observation.id,))
    if kept is not None:
        if json.loads(kept['payload']) != observation.as_dict():
            raise StateConflict(f'disposed receipt {observation.id} was re-delivered differently')
        saved = disposition(desk, observation.id)
        return dict(report=observation.as_dict(), phase='quarantined', duplicate=True,
                    disposition='quarantined-stale', publishable=False,
                    reason=saved['reason'], detail=saved['detail'])
    process, work = check_worker(desk, observation)
    if not attempt_in_service(process, work):
        return quarantine_stale_receipt(desk, observation, process, work)
    desk.sql("INSERT INTO reports(name,attempt,phase,payload) VALUES(?,?,'received',?)",
             (observation.id, observation.attempt, canonical(observation.as_dict())))
    desk.record('worker-ready', observation.attempt, observation.as_dict())
    return dict(report=observation.as_dict(), phase='received', duplicate=False,
                disposition='accepted')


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
