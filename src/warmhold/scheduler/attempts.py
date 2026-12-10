"""Track active model prewarmers and reversible placement data."""
from ..artifacts.service import get as build_for
from ..fleet.service import reserve
from ..vault.contracts import StateConflict, integer, token
from .contracts import Attempt


def job_row(desk, name):
    name = token(name, 'job')
    return desk.one('SELECT * FROM jobs WHERE name=?', (name,), missing=f'job {name} is absent')


def attempt_row(desk, name):
    token(name, 'attempt')
    row = desk.one('SELECT * FROM attempts WHERE name=?', (name,), missing=f'attempt {name} is absent')
    return Attempt(**row)


def spawn(desk, work, build, name, slot, pages=0, parent=None, pool=None):
    token(name, 'attempt')
    pages = integer(pages, 'pages', 0, build.total_pages)
    if desk.one('SELECT name FROM attempts WHERE name=?', (name,)):
        raise StateConflict(f'attempt {name} exists')
    lease = reserve(desk, slot, name, build.memory, pool)
    result = Attempt(name, work['name'], slot, lease.epoch, pages, parent, 'warming')
    desk.sql('INSERT INTO attempts(name,job,slot,epoch,pages,parent,phase) VALUES(?,?,?,?,?,?,?)',
             (result.name, result.job, result.slot, result.epoch, result.pages, result.parent, result.phase))
    desk.sql("UPDATE jobs SET active=?,phase='warming' WHERE name=?", (result.name, result.job))
    desk.record('attempt-opened', result.job, result.as_dict())
    return result


def advance(desk, name, pages):
    active = attempt_row(desk, name)
    work = job_row(desk, active.job)
    if active.phase != 'warming' or work['active'] != name:
        raise StateConflict(f'{name} is no longer an active prewarm attempt')
    image = build_for(desk, work['build'])
    pages = integer(pages, 'pages', active.pages, image.total_pages)
    if pages != active.pages:
        desk.sql('UPDATE attempts SET pages=? WHERE name=?', (pages, name))
        desk.record('pages-cached', active.job, dict(attempt=name, before=active.pages, pages=pages))
    return attempt_row(desk, name)
