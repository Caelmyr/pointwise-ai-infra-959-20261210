"""Recover evidence, observation timelines and explicit terminal reasons."""
from collections import Counter

from ..vault.contracts import BadInput, fingerprint, integer, token
from .contracts import MAX_TIME, Observation, OUTCOMES, Span
from .intake import store, window_row


def collect(desk, name, body):
    return store(desk, name, body)


def observations(desk, name):
    window_row(desk, name)
    items = desk.all('SELECT id,start,end,outcome FROM observations WHERE window=? ORDER BY id', (name,))
    return [Observation(**row) for row in items]


def inventory(desk, name):
    samples = observations(desk, name)
    counts = Counter(row.outcome for row in samples)
    oldest = max((row.age for row in samples), default=0)
    return dict(window=name, observations=len(samples), by_outcome={key: counts[key] for key in OUTCOMES},
                maximum_age=oldest, oldest_ids=[row.id for row in samples if row.age == oldest])


def browse(desk, name, outcome=None, limit=100, after=None):
    window_row(desk, name)
    limit = integer(limit, 'limit', 1, 500)
    if after is not None:
        token(after, 'after')
    if outcome is not None and outcome not in OUTCOMES:
        raise BadInput('unknown outcome filter')
    if outcome is None:
        data = desk.all('SELECT id,start,end,outcome FROM observations WHERE window=? AND id>? ORDER BY id LIMIT ?',
                        (name, after or '', limit))
    else:
        data = desk.all('SELECT id,start,end,outcome FROM observations '
                        'WHERE window=? AND id>? AND outcome=? ORDER BY id LIMIT ?', (name, after or '', outcome, limit))
    return dict(window=name, after=after, cursor=data[-1]['id'] if data else after,
                records=[dict(**row, age=row['end'] - row['start']) for row in data])


def at_age(desk, name, age):
    requested = integer(age, 'age', 1, MAX_TIME)
    items = observations(desk, name)
    rows = [row.summary_row() for row in items if row.age == requested]
    possible = sum(row.age >= requested for row in items)
    return dict(window=name, age=requested, records=rows, present=possible)


def span_report(desk, name, lower, upper):
    span = Span.parse(lower, upper)
    samples = observations(desk, name)
    selected = [row for row in samples if span.covers(row)]
    before = sum(row.age < span.lower for row in samples)
    after = len(samples) - before - len(selected)
    counts = Counter(row.outcome for row in selected)
    return dict(window=name, minimum_age=span.lower, maximum_age=span.upper, before=before,
                after=after, selected=len(selected), outcomes={key: counts[key] for key in OUTCOMES},
                records=[row.summary_row() for row in selected])


def export_observations(desk, name):
    dataset = observations(desk, name)
    items = [row.as_dict() for row in dataset]
    identities = [row.id for row in dataset]
    observed = {row.start for row in dataset}
    ages = sorted(row.age for row in dataset)
    if ages:
        coverage = dict(first_age=ages[0], last_age=ages[-1], distinct_ages=len(set(ages)))
    else:
        coverage = dict(first_age=None, last_age=None, distinct_ages=0)
    return dict(window=name, attempts=len(items), clock_origins=len(observed), records=items,
                identities=identities, payload_digest=fingerprint(items), coverage=coverage)


def observer_checklist(desk, name, expected):
    if not isinstance(expected, list) or len(expected) > 2000:
        raise BadInput('expected observer IDs must be a list of at most 2000 items')
    wanted = {token(item, 'observer attempt') for item in expected}
    dataset = observations(desk, name)
    received = {row.id for row in dataset}
    return dict(window=name, expected=len(wanted), received=len(received),
                received_expected=sorted(wanted & received), missing=sorted(wanted - received),
                extra=sorted(received - wanted), duplicate_expected=len(expected) - len(wanted))


def compare_records(desk, before, after):
    a = {row.id: row for row in observations(desk, before)}
    b = {row.id: row for row in observations(desk, after)}
    both = set(a) & set(b)
    shifted = []
    changed = []
    for identity in sorted(both):
        old, fresh = a[identity], b[identity]
        if (old.age, old.outcome) != (fresh.age, fresh.outcome):
            changed.append(dict(id=identity, before=old.summary_row(), after=fresh.summary_row()))
        elif old.start != fresh.start:
            shifted.append(dict(id=identity, offset=fresh.start - old.start))
    return dict(before=before, after=after, only_before=sorted(a.keys() - b.keys()),
                only_after=sorted(b.keys() - a.keys()), shared=len(both), changed=changed,
                shifted=shifted, same_clock=len(both) - len(changed) - len(shifted))


def gap_history(desk, name, expected):
    view = observer_checklist(desk, name, expected)
    evidence = export_observations(desk, name)
    found = {item['id']: item['outcome'] for item in evidence['records']}
    view['received_outcomes'] = {identity: found[identity] for identity in view['received_expected']}
    view['payload_digest'] = evidence['payload_digest']
    return view
