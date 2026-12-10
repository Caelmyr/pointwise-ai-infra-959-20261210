"""Existing readiness dashboard for completed and unfinished attempts."""
from collections import Counter
from fractions import Fraction

from ..telemetry.contracts import OUTCOMES
from ..vault.contracts import BadInput
from .contracts import Point


def curve(observations):
    times = {}
    for row in observations:
        endings = times.setdefault(row.age, Counter())
        endings[row.outcome == 'ready'] += 1
    remaining = len(observations)
    waiting = Fraction(1)
    output = []
    for age, events in sorted(times.items()):
        completed = events[True]
        waiting *= Fraction(remaining - completed, remaining)
        endings = completed + events[False]
        output.append(Point(age, remaining, completed, endings, 1 - waiting))
        remaining -= endings
    return output


def rank_value(ordered, percentile):
    if not 1 <= percentile <= 100:
        raise BadInput('percentile must be in [1, 100]')
    if not ordered:
        return None
    position = (len(ordered) * percentile + 99) // 100
    return ordered[position - 1]


def at_horizon(points, horizon):
    ready = Fraction(0)
    for point in points:
        if point.age > horizon:
            break
        ready = point.ready
    return ready


def report(window, rows):
    points = curve(rows)
    completed = sorted(row.age for row in rows if row.outcome == 'ready')
    count = Counter(row.outcome for row in rows)
    estimate = at_horizon(points, window.horizon) if any(row.age >= window.horizon for row in rows) else None
    proposed = None if estimate is None or len(rows) < window.minimum else estimate >= window.threshold
    return dict(window=window.as_dict(), attempts=len(rows), endpoint_counts={name: count[name] for name in OUTCOMES},
                completed_ages=completed, completed_p50=rank_value(completed, 50), completed_p95=rank_value(completed, 95),
                curve=[point.as_dict() for point in points], ready_estimate=None if estimate is None else str(estimate),
                threshold_met=proposed)


def schedule(window, rows, requested):
    points = curve(rows)
    latest = points[-1].age if points else 0
    output = []
    for horizon in requested:
        available = horizon <= latest
        proposed = at_horizon(points, horizon) if available else None
        supported = available and len(rows) >= window.minimum
        output.append(dict(horizon=horizon, observed=available, estimate=str(proposed) if available else None,
                           threshold_met=proposed >= window.threshold if supported else None))
    return output
