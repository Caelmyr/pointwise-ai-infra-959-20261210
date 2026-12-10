"""Checkpoint-anchored readiness estimate and the executable disposition chain."""
from fractions import Fraction
import re

from ..telemetry.contracts import MAX_TIME
from ..telemetry.service import observations
from ..vault.contracts import BadInput, fingerprint, integer, token
from ..windows.dashboard import report as legacy_report
from ..windows.service import get as window_for
from ..scheduler import service as scheduling
from .contracts import TriageRequest

# Evidence classes at the checkpoint age.  The naming is the read-back
# vocabulary used by ``diagnose`` and ``compare-diagnosis``.
READY_BY_CHECKPOINT = 'ready_by_checkpoint'
READY_AFTER_CHECKPOINT = 'ready_after_checkpoint'
REVOKED_BEFORE = 'revoked_before_checkpoint'
REVOKED_AFTER = 'revoked_after_checkpoint'
WATCH_BEFORE = 'watch_stopped_before_checkpoint'
WATCH_AFTER = 'watch_stopped_after_checkpoint'

CLASS_ORDER = (READY_BY_CHECKPOINT, READY_AFTER_CHECKPOINT, REVOKED_BEFORE,
               REVOKED_AFTER, WATCH_BEFORE, WATCH_AFTER)

STATUS_SUPPORTED = 'supported'
STATUS_PENDING = 'pending-proof'

DISPOSITION_KEEP = 'keep-cold-start'
DISPOSITION_HANDBACK = 'hand-back-slot'
DISPOSITION_AWAIT = 'await-evidence'

_AGE_TEXT = re.compile(r'[0-9]+')


def coerce_age(value):
    """Accept the CLI int and the HTTP query string form of an age."""
    if value is None:
        return None
    if isinstance(value, bool):
        raise BadInput('age must be an integer')
    if isinstance(value, int):
        age = value
    elif isinstance(value, str) and _AGE_TEXT.fullmatch(value.strip()):
        age = int(value.strip())
    else:
        raise BadInput('age must be an integer between 1 and %d' % MAX_TIME)
    return integer(age, 'age', 1, MAX_TIME)


def classify(row, age):
    """Place one independent attempt in its checkpoint evidence class.

    ``row.age`` is ``end - start`` on that attempt's own monotonic clock, so
    moving the clock origin (adding one constant to both endpoints) leaves the
    class unchanged.
    """
    if row.age <= age:
        if row.outcome == 'ready':
            return READY_BY_CHECKPOINT
        if row.outcome == 'revoked':
            return REVOKED_BEFORE
        return WATCH_BEFORE
    if row.outcome == 'ready':
        return READY_AFTER_CHECKPOINT
    if row.outcome == 'revoked':
        return REVOKED_AFTER
    return WATCH_AFTER


def fraction_text(value):
    return str(value)


def evaluate(window, rows, age):
    """Compute the semantics-aware verdict from normalized records.

    The point estimate is the confirmed-ready share of the attempts whose
    checkpoint status is resolved: every attempt except a ``watch-stop`` whose
    observation budget ended at or before the checkpoint.  Early revocations
    stay in the denominator as definitive non-ready evidence; early budget
    stops are censored and only bound the estimate.
    """
    counts = {key: 0 for key in CLASS_ORDER}
    ages = []
    origins = set()
    for row in rows:
        counts[classify(row, age)] += 1
        ages.append(row.age)
        origins.add(row.start)

    total = len(rows)
    early_censored = counts[WATCH_BEFORE]
    resolved = total - early_censored
    confirmed_ready = counts[READY_BY_CHECKPOINT]

    pending_reasons = []
    if total < window.minimum:
        pending_reasons.append('observation_count_below_minimum:'
                               f'{total}<{window.minimum}')
    if not rows or max(ages) < age:
        pending_reasons.append('tracking_length_below_horizon:'
                               f'max_age={max(ages) if ages else 0}<{age}')
    if resolved == 0:
        pending_reasons.append('no_resolved_evidence_at_checkpoint')

    status = STATUS_PENDING if pending_reasons else STATUS_SUPPORTED

    estimate = None
    lower = upper = None
    threshold_met = None
    margin = None
    disposition = DISPOSITION_AWAIT
    basis = []
    if status == STATUS_SUPPORTED:
        estimate = Fraction(confirmed_ready, resolved)
        lower = Fraction(confirmed_ready, total)
        upper = Fraction(confirmed_ready + early_censored, total)
        threshold_met = estimate >= window.threshold
        margin = estimate - window.threshold
        if threshold_met:
            disposition = DISPOSITION_KEEP
            basis.append(
                f'At age {age}, {confirmed_ready}/{resolved} resolved attempts were '
                f'confirmed ready by the checkpoint ({fraction_text(estimate)}); '
                f'threshold {window.spec()["threshold"]} is met '
                f'(margin {fraction_text(margin)}).')
            if early_censored:
                basis.append(
                    f'{early_censored} early watch-stop record(s) exhausted the '
                    'pre-allocated budget before the checkpoint and are treated as '
                    'unresolved censoring, not as failures; the exact bounded range is '
                    f'[{fraction_text(lower)}, {fraction_text(upper)}].')
            basis.append('Keep the original cold start; publish when the current '
                         "attempt's complete ready receipt is validated.")
        else:
            disposition = DISPOSITION_HANDBACK
            basis.append(
                f'At age {age}, only {confirmed_ready}/{resolved} resolved attempts '
                f'were confirmed ready by the checkpoint ({fraction_text(estimate)}); '
                f'threshold {window.spec()["threshold"]} is not met '
                f'(short by {fraction_text(-margin)}).')
            revoked_early = counts[REVOKED_BEFORE]
            if revoked_early:
                basis.append(
                    f'{revoked_early} attempt(s) had their device withdrawn at or '
                    'before the checkpoint and can never become ready; they remain '
                    'counted as definitive non-ready evidence.')
            basis.append('Hand the source slot back through the transfer or defer '
                         'chain so the slot can accept another job.')
    else:
        basis.append('Evidence is insufficient for a checkpoint verdict; the '
                     'window stays in the pending-proof state and its history is '
                     'preserved. Collect more observations or extend tracked '
                     'length before disposing the slot.')

    legacy = legacy_report(window, rows)
    distinct_ages = sorted(set(ages))
    return {
        'window': window.as_dict(),
        'age': age,
        'status': status,
        'pending_reasons': pending_reasons,
        'observation_window': {
            'kind': 'checkpoint-age',
            'adopted_age': age,
            'threshold': window.spec()['threshold'],
            'rule': ('ready with age <= adopted_age is confirmed ready; revoked is '
                     'a definitive ended attempt and counts as non-ready; '
                     'watch-stop at age <= adopted_age is budget-censored and '
                     'excluded from the resolved denominator; records ending after '
                     'the checkpoint were observed across it and resolve it'),
            'minimum_observed_age': min(ages) if ages else None,
            'maximum_observed_age': max(ages) if ages else None,
            'distinct_ages': distinct_ages,
            'clock_origins': len(origins),
            'record_count': total,
        },
        'sample': {
            'total': total,
            'minimum_required': window.minimum,
            'resolved_at_checkpoint': resolved,
            'censored_before_checkpoint': early_censored,
        },
        'evidence_classes': {key: counts[key] for key in CLASS_ORDER},
        'estimate': None if estimate is None else fraction_text(estimate),
        'estimate_decimal': None if estimate is None else float(estimate),
        'bounds': None if lower is None else {
            'conservative_lower': fraction_text(lower),
            'complete_case_point': fraction_text(estimate),
            'optimistic_upper': fraction_text(upper),
        },
        'threshold': window.spec()['threshold'],
        'threshold_met': threshold_met,
        'margin': None if margin is None else fraction_text(margin),
        'disposition': disposition,
        'basis': ' '.join(basis),
        'legacy_dashboard': {
            'ready_estimate': legacy['ready_estimate'],
            'threshold_met': legacy['threshold_met'],
            'endpoint_counts': legacy['endpoint_counts'],
            'completed_ages': legacy['completed_ages'],
        },
    }


def diagnose(desk, name, age=None):
    """Read-only verdict for one window at its configured or given age."""
    token(name, 'window')
    settings = window_for(desk, name)
    checkpoint = settings.horizon if age is None else coerce_age(age)
    rows = observations(desk, name)
    verdict = evaluate(settings, rows, checkpoint)
    digest = fingerprint(dict(settings=settings.spec(),
                             samples=[row.as_dict() for row in rows]))
    verdict['evidence'] = {
        'digest': digest,
        'sealed_digest': settings.digest,
        'sealed': settings.digest is not None,
        'pinned': settings.digest is not None and settings.digest == digest,
    }
    return verdict


def compare_diagnosis(desk, left, right):
    """Contrast two windows under the new evidence semantics."""
    token(left, 'left window')
    token(right, 'right window')
    a = diagnose(desk, left)
    b = diagnose(desk, right)
    contrast = {
        'age': a['age'],
        'threshold': a['threshold'],
        'estimates': {left: a['estimate'], right: b['estimate']},
        'statuses': {left: a['status'], right: b['status']},
        'threshold_met': {left: a['threshold_met'], right: b['threshold_met']},
        'dispositions': {left: a['disposition'], right: b['disposition']},
        'new_verdict_differs': (a['threshold_met'] != b['threshold_met']
                                or a['status'] != b['status']),
        'legacy_estimates': {left: a['legacy_dashboard']['ready_estimate'],
                            right: b['legacy_dashboard']['ready_estimate']},
        'legacy_threshold_met': {left: a['legacy_dashboard']['threshold_met'],
                                right: b['legacy_dashboard']['threshold_met']},
        'legacy_dashboard_equal': a['legacy_dashboard'] == b['legacy_dashboard'],
    }
    return dict(left=left, right=right, contrast=contrast,
                left_verdict=a, right_verdict=b)


def _decision_summary(verdict):
    return dict(window=verdict['window']['name'], age=verdict['age'],
                status=verdict['status'], estimate=verdict['estimate'],
                threshold=verdict['threshold'], threshold_met=verdict['threshold_met'],
                disposition=verdict['disposition'],
                evidence_digest=verdict['evidence']['digest'])


def triage(desk, body):
    """Run diagnosis and, only on a supported miss, apply the handback chain.

    A supported pass keeps the cold start untouched.  A pending-proof window
    never moves a slot: the operator must first strengthen the evidence.  The
    applied handback goes through the existing scheduler entrypoint in the same
    transaction, so release, attempt retirement, snapshot/queue and the move
    record commit together.
    """
    request = TriageRequest.parse(body)
    verdict = diagnose(desk, request.handback.window, request.age)
    decision_sequence = desk.record('triage-decision', request.handback.window,
                                    dict(request=request.summary(),
                                         decision=_decision_summary(verdict)))
    if verdict['status'] == STATUS_PENDING:
        return dict(action=STATUS_PENDING, decision_sequence=decision_sequence,
                    diagnosis=verdict,
                    next_step='strengthen evidence (more observations or longer '
                              'tracking), then re-run diagnose/triage; no slot was moved')
    if verdict['threshold_met']:
        return dict(action=DISPOSITION_KEEP, decision_sequence=decision_sequence,
                    diagnosis=verdict,
                    next_step='keep the active attempt; receive its complete ready '
                              'receipt with receive-ready, publish with mount, then '
                              'invoke the job')
    applied = scheduling.handback(desk, request.handback_document())
    return dict(action=DISPOSITION_HANDBACK, decision_sequence=decision_sequence,
                diagnosis=verdict, handback=applied)
