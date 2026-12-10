"""Slot claims compare the actual lease and account for model footprint."""
from ..vault.contracts import StateConflict, token
from .contracts import Lease, Slot


def get(desk, name):
    token(name, 'slot')
    found = desk.one('SELECT * FROM slots WHERE name=?', (name,), missing=f'slot {name} is unknown')
    return Slot.from_row(found)


def claim(desk, name, attempt, memory, pool=None):
    slot = get(desk, name)
    token(attempt, 'attempt')
    if slot.attempt is not None:
        raise StateConflict(f'{slot.name} is occupied by {slot.attempt}')
    if memory > slot.memory or (pool is not None and pool != slot.pool):
        raise StateConflict(f'{slot.name} lacks the requested pool or memory')
    lease = Lease(slot.name, slot.epoch + 1, attempt)
    desk.sql('UPDATE slots SET attempt=?,epoch=? WHERE name=?', (attempt, lease.epoch, slot.name))
    desk.record('slot-claimed', slot.name, dict(**lease.as_dict(), memory=memory, pool=slot.pool))
    return lease


def release(desk, lease):
    slot = get(desk, lease.slot)
    if not lease.aliases(slot):
        raise StateConflict(f'{lease.slot} has a different current lease')
    desk.sql('UPDATE slots SET attempt=NULL WHERE name=?', (slot.name,))
    detail = dict(**lease.as_dict(), pool=slot.pool, previous=slot.attempt, available=True)
    desk.record('slot-released', slot.name, detail)
    return detail


def candidate(desk, pool, memory, exclude=()):
    rows = desk.all('SELECT * FROM slots WHERE pool=? AND memory>=? AND attempt IS NULL ORDER BY memory,name',
                    (pool, memory))
    return next((Slot.from_row(row) for row in rows if row['name'] not in exclude), None)


def fitting(desk, pool, memory):
    rows = desk.all('SELECT * FROM slots ORDER BY memory,name')
    compatible = []
    blocked = []
    for data in rows:
        slot = Slot.from_row(data)
        if slot.pool == pool and slot.memory >= memory and slot.attempt is None:
            compatible.append(dict(**slot.as_dict(), headroom=slot.memory - memory))
            continue
        reasons = []
        if slot.pool != pool:
            reasons.append('pool')
        if slot.memory < memory:
            reasons.append('memory')
        if slot.attempt is not None:
            reasons.append('occupied')
        blocked.append(dict(slot=slot.name, reasons=reasons))
    return compatible, blocked
