"""Normalize incoming observations and resolve replay identities."""
from ..vault.contracts import BadInput, StateConflict, token
from .contracts import Observation


def window_row(desk, name):
    token(name, 'window')
    return desk.one('SELECT * FROM windows WHERE name=?', (name,), missing=f'window {name} is absent')


def parse_delivery(raw):
    if not isinstance(raw, list) or not 1 <= len(raw) <= 1024:
        raise BadInput('a delivery must contain between 1 and 1024 observations')
    by_id = {}
    for body in raw:
        row = Observation.parse(body)
        earlier = by_id.setdefault(row.id, row)
        if earlier != row:
            raise StateConflict(f'inconsistent observation {row.id} inside delivery')
    return list(by_id.values()), len(raw) - len(by_id)


def store(desk, name, raw):
    record = window_row(desk, name)
    parsed, duplicates = parse_delivery(raw)
    added = []
    for row in parsed:
        existing = desk.one('SELECT id,start,end,outcome FROM observations WHERE window=? AND id=?', (name, row.id))
        if existing is not None:
            if existing != row.as_dict():
                raise StateConflict(f'observation {row.id} was recorded differently')
            duplicates += 1
            continue
        if record['digest'] is not None:
            raise StateConflict(f'window {name} is sealed')
        desk.sql('INSERT INTO observations(window,id,start,end,outcome) VALUES(?,?,?,?,?)',
                 (name, row.id, row.start, row.end, row.outcome))
        added.append(row.id)
    if added:
        desk.record('observations-recorded', name, dict(count=len(added), ids=added))
    return dict(window=name, added=added, duplicates=duplicates)
