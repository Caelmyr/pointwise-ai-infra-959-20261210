"""Register devices and show their current pool usage."""
import json

from ..vault.contracts import BadInput, StateConflict, integer
from .allocator import candidate, claim, fitting, get, release
from .contracts import POOLS, Slot, pool_name


def register(desk, body):
    slot = Slot.declare(body)
    old = desk.one('SELECT * FROM slots WHERE name=?', (slot.name,))
    if old is not None:
        current = Slot.from_row(old)
        if (current.pool, current.memory) != (slot.pool, slot.memory):
            raise StateConflict(f'slot {slot.name} is registered with another pool or size')
        return dict(**current.as_dict(), duplicate=True)
    desk.sql('INSERT INTO slots(name,pool,memory) VALUES(?,?,?)', (slot.name, slot.pool, slot.memory))
    desk.record('slot-registered', slot.name, slot.as_dict())
    return dict(**slot.as_dict(), duplicate=False)


def census(desk, pool=None):
    ordered = [Slot.from_row(row) for row in desk.all('SELECT * FROM slots ORDER BY pool,name')]
    if pool is not None and pool not in POOLS:
        raise BadInput(f'unknown device pool {pool}')
    totals = {key: dict(pool=key, devices=0, available=0, available_memory=0, occupied=0)
              for key in (POOLS if pool is None else (pool,))}
    result = []
    for slot in ordered:
        if slot.pool not in totals:
            continue
        group = totals[slot.pool]
        group['devices'] += 1
        if slot.attempt is None:
            group['available'] += 1
            group['available_memory'] += slot.memory
        else:
            group['occupied'] += 1
        result.append(slot.as_dict())
    return dict(slots=result, pools=list(totals.values()))


def suggest(desk, pool, memory):
    if pool not in POOLS:
        raise BadInput(f'unknown device pool {pool}')
    size = integer(memory, 'memory', 1, 1048576)
    slot = candidate(desk, pool, size)
    return dict(pool=pool, requested_memory=size, suggestion=None if slot is None else slot.as_dict())


def usage(desk, name):
    slot = get(desk, name)
    return dict(slot=slot.as_dict(), history=desk.changes(subject=slot.name))


def release_attempt(desk, lease):
    return release(desk, lease)


def reserve(desk, name, attempt, memory, pool=None):
    return claim(desk, name, attempt, memory, pool)


def fit_report(desk, pool, memory):
    name = pool_name(pool)
    required = integer(memory, 'memory', 1, 1048576)
    candidates, excluded = fitting(desk, name, required)
    return dict(pool=name, requested_memory=required, candidates=candidates, excluded=excluded,
                available_candidate_memory=sum(item['memory'] for item in candidates))


def lease_history(desk, name):
    current = get(desk, name)
    rows = desk.all('SELECT sequence,action,payload FROM changes WHERE subject=? '
                    "AND action IN ('slot-claimed','slot-released') ORDER BY sequence", (name,))
    epochs = {}
    for row in rows:
        detail = json.loads(row['payload'])
        epoch = detail['epoch']
        record = epochs.setdefault(epoch, dict(attempt=detail['attempt'], epoch=epoch, claimed=None, released=None))
        key = 'claimed' if row['action'] == 'slot-claimed' else 'released'
        record[key] = row['sequence']
    return dict(slot=current.as_dict(), history=list(epochs.values()))


def verify_leases(desk):
    fleet = census(desk)['slots']
    errors = []
    for device in fleet:
        periods = lease_history(desk, device['name'])['history']
        present = [row for row in periods if row['released'] is None]
        claimed_count = len(periods)
        occupant = device['attempt']
        expected = [] if occupant is None else [occupant]
        active = [row['attempt'] for row in present]
        if active != expected or claimed_count != device['epoch']:
            errors.append(dict(slot=device['name'], expected=expected, active=active,
                               device_epoch=device['epoch'], journal_epochs=claimed_count))
    return dict(checked=len(fleet), matching=not errors, errors=errors)
