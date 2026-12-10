"""Publish a model route and run its local prediction probe."""
from ..artifacts.service import get as build_for, probe_batch, run_probe
from ..scheduler.service import attempt, job
from ..vault.contracts import StateConflict, token
from .contracts import Mount


def check_worker(desk, observation):
    process = attempt(desk, observation.attempt)
    work = job(desk, process.job)
    build = build_for(desk, work['build'])
    if (process.slot, process.epoch) != (observation.slot, observation.epoch):
        raise StateConflict('report slot and epoch do not belong to the attempt')
    if (observation.build, observation.digest) != (build.name, build.digest):
        raise StateConflict('worker reported a different artifact than the scheduled build')
    if observation.pages != build.total_pages:
        raise StateConflict('worker has not finished prewarming this build')
    return process, work


def route(desk, name):
    token(name, 'job')
    row = desk.one('SELECT * FROM mounts WHERE job=?', (name,), missing=f'job {name} has no mounted model')
    return Mount(**row)


def apply(desk, observation):
    process, work = check_worker(desk, observation)
    if work['active'] == process.name:
        desk.sql("UPDATE jobs SET phase='serving' WHERE name=?", (work['name'],))
        desk.sql("UPDATE attempts SET phase='mounted',pages=? WHERE name=?", (observation.pages, process.name))
    desk.sql('INSERT INTO mounts(job,report,attempt,build,slot,epoch) VALUES(?,?,?,?,?,?) '
             'ON CONFLICT(job) DO UPDATE SET report=excluded.report, attempt=excluded.attempt, '
             'build=excluded.build, slot=excluded.slot, epoch=excluded.epoch',
             (work['name'], observation.id, process.name, observation.build, process.slot, process.epoch))
    return route(desk, work['name'])


def predict(desk, name, values):
    mount = route(desk, name)
    score = run_probe(desk, mount.build, values)
    return dict(**mount.as_dict(), output=score)


def predict_many(desk, name, values):
    mount = route(desk, name)
    return dict(**mount.as_dict(), output=probe_batch(desk, mount.build, values))


def catalogue(desk, build=None):
    base = ('SELECT m.*, b.digest, s.attempt AS current_occupant, j.phase AS job_phase '
            'FROM mounts m JOIN builds b ON b.name=m.build JOIN slots s ON s.name=m.slot '
            'JOIN jobs j ON j.name=m.job ')
    if build is None:
        joined = desk.all(base + 'ORDER BY m.job')
    else:
        image = build_for(desk, build)
        joined = desk.all(base + 'WHERE m.build=? ORDER BY m.job', (image.name,))
    pools = sorted({row['slot'] for row in joined})
    return dict(routes=joined, active_builds=sorted({row['build'] for row in joined}),
                route_slots=pools, size=len(joined))
