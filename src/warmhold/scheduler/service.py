"""Manual handbacks, queued jobs and device placement receipts."""
import json

from ..artifacts import service as builds
from ..fleet.service import release_attempt
from ..vault.contracts import Absent, StateConflict, canonical, exact_keys, token
from ..windows.service import get as window_for
from .attempts import advance, attempt_row, job_row, spawn
from .contracts import Handback


def launch(desk, body):
    exact_keys(body, ('job', 'build', 'attempt', 'slot'), ('pages',))
    name = token(body['job'], 'job')
    build = builds.get(desk, body['build'])
    if desk.one('SELECT name FROM jobs WHERE name=?', (name,)):
        raise StateConflict(f'job {name} already exists')
    desk.sql("INSERT INTO jobs(name,build,phase) VALUES(?,?,'starting')", (name, build.name))
    work = job_row(desk, name)
    return spawn(desk, work, build, body['attempt'], body['slot'], body.get('pages', 0)).as_dict()


def progress(desk, name, pages):
    return advance(desk, name, pages).as_dict()


def details(desk, name):
    work = job_row(desk, name)
    history = desk.all('SELECT * FROM attempts WHERE job=? ORDER BY rowid', (name,))
    pending = desk.one('SELECT serial,prior FROM queue WHERE job=? AND next IS NULL', (name,))
    return dict(job=work, attempts=history, queued=pending)


def attempt(desk, name):
    return attempt_row(desk, name)


def job(desk, name):
    return job_row(desk, name)


def handback(desk, body):
    request = Handback.parse(body)
    past = desk.one('SELECT payload FROM moves WHERE name=?', (request.id,))
    if past:
        saved = json.loads(past['payload'])
        if request.as_dict() != saved['request']:
            raise StateConflict(f'handback {request.id} already belongs to a different request')
        return dict(**saved, duplicate=True)
    window = window_for(desk, request.window)
    if window.digest is None:
        raise StateConflict('handback must cite a sealed observation window')
    work = job_row(desk, request.job)
    if work['phase'] != 'warming' or work['active'] is None:
        raise StateConflict(f'job {request.job} has no warmup to hand back')
    prior = attempt_row(desk, work['active'])
    if request.destination == prior.slot:
        raise StateConflict('transfer must place the replacement on a different slot')
    build = builds.get(desk, work['build'])
    released = release_attempt(desk, prior.lease)
    desk.sql("UPDATE attempts SET phase='retired' WHERE name=?", (prior.name,))
    completed = dict(request=request.as_dict(), evidence=window.digest, released=released,
                     snapshot=None, replacement=None, queue_serial=None)
    if request.mode == 'transfer':
        saved = builds.make_snapshot(build, prior.name, prior.pages)
        pages = builds.restore_snapshot(build, saved)
        next_attempt = spawn(desk, work, build, request.next_attempt, request.destination,
                             pages, prior.name, 'standby')
        completed.update(snapshot=saved, replacement=next_attempt.as_dict())
    else:
        cursor = desk.sql('INSERT INTO queue(job,prior) VALUES(?,?)', (work['name'], prior.name))
        desk.sql("UPDATE jobs SET phase='deferred',active=NULL WHERE name=?", (work['name'],))
        completed['queue_serial'] = cursor.lastrowid
    desk.sql('INSERT INTO moves(name,job,window,payload) VALUES(?,?,?,?)',
             (request.id, request.job, request.window, canonical(completed)))
    desk.record('handback-applied', request.job, completed)
    return dict(**completed, duplicate=False)


def queue(desk, include_dispatched=False):
    query = 'SELECT * FROM queue' + ('' if include_dispatched else ' WHERE next IS NULL') + ' ORDER BY serial'
    return desk.all(query)


def dispatch(desk, raw):
    exact_keys(raw, ('attempt', 'slot'))
    row = desk.one('SELECT * FROM queue WHERE next IS NULL ORDER BY serial LIMIT 1', missing='queue is empty')
    work = job_row(desk, row['job'])
    if work['phase'] != 'deferred':
        raise StateConflict('queue entry and job phase disagree')
    build = builds.get(desk, work['build'])
    assigned = spawn(desk, work, build, raw['attempt'], raw['slot'], parent=row['prior'])
    desk.sql('UPDATE queue SET next=? WHERE serial=?', (assigned.name, row['serial']))
    desk.record('queued-attempt-started', work['name'], dict(serial=row['serial'], attempt=assigned.name))
    return dict(serial=row['serial'], attempt=assigned.as_dict())


def show_handback(desk, name):
    token(name, 'handback')
    row = desk.one('SELECT payload FROM moves WHERE name=?', (name,))
    if row is None:
        raise Absent(f'handback {name} is absent')
    return json.loads(row['payload'])


def pending_position(desk, name):
    work = job_row(desk, name)
    selected = desk.one('SELECT * FROM queue WHERE job=? AND next IS NULL ORDER BY serial LIMIT 1', (name,))
    if selected is None:
        return dict(job=name, phase=work['phase'], queued=False, position=None)
    ahead = desk.one('SELECT count(*) AS value FROM queue WHERE next IS NULL AND serial<?', (selected['serial'],))
    image = builds.get(desk, work['build'])
    return dict(job=name, phase=work['phase'], queued=True, position=ahead['value'] + 1,
                queue_serial=selected['serial'], required_memory=image.memory, prior=selected['prior'])
