"""Define review windows, pin their evidence and expose operator reports."""
from ..telemetry.service import observations
from ..telemetry.contracts import MAX_TIME
from ..vault.contracts import BadInput, StateConflict, exact_keys, fingerprint, integer, token
from .contracts import Window
from .dashboard import report, schedule


def get(desk, name):
    token(name, 'window')
    raw = desk.one('SELECT * FROM windows WHERE name=?', (name,), missing=f'window {name} is absent')
    return Window.decode(raw)


def open_window(desk, request):
    value = Window.parse(request)
    existing = desk.one('SELECT * FROM windows WHERE name=?', (value.name,))
    if existing:
        old = Window.decode(existing)
        if value.spec() != old.spec():
            raise StateConflict(f'window {value.name} already has different readiness settings')
        return dict(**old.as_dict(), duplicate=True)
    desk.sql('INSERT INTO windows(name,horizon,threshold,minimum) VALUES(?,?,?,?)',
             (value.name, value.horizon, str(value.threshold), value.minimum))
    desk.record('window-created', value.name, value.spec())
    return dict(**value.as_dict(), duplicate=False)


def seal(desk, name):
    settings = get(desk, name)
    samples = observations(desk, name)
    if len(samples) < settings.minimum:
        raise StateConflict(f'{name} needs {settings.minimum} observations before sealing')
    digest = fingerprint(dict(settings=settings.spec(), samples=[row.as_dict() for row in samples]))
    if settings.digest is not None:
        if settings.digest != digest:
            raise StateConflict('sealed evidence fingerprint failed verification')
        return dict(**settings.as_dict(), duplicate=True, attempts=len(samples))
    desk.sql('UPDATE windows SET digest=? WHERE name=?', (digest, name))
    desk.record('window-sealed', name, dict(digest=digest, attempts=len(samples)))
    return dict(**get(desk, name).as_dict(), duplicate=False, attempts=len(samples))


def summary(desk, name):
    return report(get(desk, name), observations(desk, name))


def list_windows(desk):
    return [Window.decode(item).as_dict() for item in desk.all('SELECT * FROM windows ORDER BY name')]


def compare(desk, left, right):
    a, b = summary(desk, left), summary(desk, right)
    values = ('attempts', 'endpoint_counts', 'completed_ages', 'completed_p50', 'completed_p95', 'curve', 'ready_estimate')
    matching = [key for key in values if a[key] == b[key]]
    return dict(left=left, right=right, equal=matching, different=sorted(set(values) - set(matching)),
                decisions={left: a['threshold_met'], right: b['threshold_met']})


def review_schedule(desk, name, horizons):
    if not isinstance(horizons, list) or not 1 <= len(horizons) <= 100:
        raise BadInput('schedule requires between 1 and 100 ages')
    selected = sorted({integer(horizon, 'horizon', 1, MAX_TIME) for horizon in horizons})
    config = get(desk, name)
    evidence = observations(desk, name)
    return dict(window=name, evidence=config.digest, attempts=len(evidence),
                threshold=str(config.threshold), reports=schedule(config, evidence, selected))


def signed_report(desk, name):
    row = get(desk, name)
    if row.digest is None:
        raise StateConflict('the review window is not sealed')
    rows = observations(desk, name)
    still = fingerprint(dict(settings=row.spec(), samples=[item.as_dict() for item in rows]))
    if still != row.digest:
        raise StateConflict('sealed evidence has changed')
    rendered = report(row, rows)
    return dict(digest=still, report_digest=fingerprint(rendered), view=rendered)


def verify_report(desk, name, supplied):
    exact_keys(supplied, ('digest', 'report_digest', 'view'))
    current = signed_report(desk, name)
    if supplied['digest'] != current['digest']:
        raise StateConflict('report cites a different sealed evidence window')
    if fingerprint(supplied['view']) != supplied['report_digest'] or supplied != current:
        raise StateConflict('dashboard export differs from the sealed report')
    return dict(window=name, evidence=current['digest'], report_digest=current['report_digest'], verified=True)
