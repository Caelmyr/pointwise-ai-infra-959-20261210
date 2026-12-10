#!/usr/bin/env python3
"""Repeatable CLI verification for the Warmhold diagnosis and disposition chain.

Runs the real ``warmhold`` CLI in a fresh process per step against
``state/verify-chain.sqlite`` (deleted and rebuilt on every run) and asserts the
whole operator story from the task:

  1. the two sealed ``examples`` windows reproduce the old, indistinguishable
     dashboard (both look ready at age 4);
  2. the new evidence diagnosis separates them: ``late`` reaches 3/10
     (keep the cold start), ``early`` is below (hand back ``copper``);
  3. an ordinary keep-path window really publishes a model and scores
     ``[2, 4] -> 9/4``;
  4. the chosen default strategy (transfer with snapshot resume) moves
     ``vision/try-1`` (3/4 pages) to ``indigo`` as ``try-2`` and releases
     ``copper``; ``copper`` is then claimed by another job and a defer queue
     entry persists;
  5. the legitimate ``try-2`` receipt is published and ``invoke vision 2,4``
     returns ``9/4`` on ``indigo``;
  6. the late ``try-1`` ready receipt arriving after handback is preserved in
     the durable disposition ledger (readable from a fresh process), never
     published, and cannot restore the route; the new attempt keeps serving
     ``9/4``; replay and conflicting re-delivery are handled safely.

Only the Python 3.11 standard library is used.  Run:

    python3 scripts/verify_chain.py
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / 'examples'
DB = ROOT / 'state' / 'verify-chain.sqlite'
FIXTURES = ROOT / 'state' / 'verify-fixtures'

FAILURES: list[str] = []
CHECKS = 0


def check(name: str, condition: bool, detail: object = '') -> None:
    global CHECKS
    CHECKS += 1
    if condition:
        print(f'  PASS  {name}')
    else:
        FAILURES.append(f'{name} :: {detail}')
        print(f'  FAIL  {name} :: {detail}')


def write_fixture(filename: str, payload: object) -> Path:
    FIXTURES.mkdir(parents=True, exist_ok=True)
    path = FIXTURES / filename
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
    return path


def cli(*args: str, expect: int = 0):
    """Run one CLI invocation; parse JSON stdout/stderr and assert exit code."""
    env = os.environ.copy()
    src = str(ROOT / 'src')
    env['PYTHONPATH'] = src + (os.pathsep + env['PYTHONPATH'] if env.get('PYTHONPATH') else '')
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    proc = subprocess.run(
        [sys.executable, '-m', 'warmhold', '--db', str(DB), *args],
        cwd=str(ROOT), env=env, text=True, capture_output=True, timeout=60)
    if proc.returncode != expect:
        raise AssertionError(
            f"CLI {args[:3]} expected exit {expect}, got {proc.returncode}\n"
            f'stdout: {proc.stdout[:2000]}\nstderr: {proc.stderr[:2000]}')
    text = proc.stdout.strip() if proc.returncode == 0 else proc.stderr.strip()
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


def fresh_db() -> None:
    DB.parent.mkdir(parents=True, exist_ok=True)
    for suffix in ('', '-wal', '-shm'):
        path = Path(str(DB) + suffix)
        if path.exists():
            path.unlink()


def section(title: str) -> None:
    print(f'\n== {title} ==')


def main() -> int:
    fresh_db()
    print(f'Warmhold chain verification  (db={DB})')

    # ---------------------------------------------------------------- setup
    section('1. Register slots and the catalogued model')
    copper = cli('add-slot', str(EXAMPLES / 'copper.json'))
    indigo = cli('add-slot', str(EXAMPLES / 'indigo.json'))
    bronze_path = write_fixture('bronze.json', {'name': 'bronze', 'memory': 12, 'pool': 'surge'})
    bronze = cli('add-slot', str(bronze_path))
    model = cli('add-build', str(EXAMPLES / 'model.json'))
    digest = model['digest']
    check('copper registered as surge slot', copper['name'] == 'copper' and copper['pool'] == 'surge')
    check('indigo registered as standby spare', indigo['name'] == 'indigo' and indigo['pool'] == 'standby')
    check('bronze registered for the keep-path track', bronze['name'] == 'bronze')
    check('vision-r4 digest is a 64-hex artifact id', len(digest) == 64)

    # ------------------------------------------------------------- windows
    section('2. Open and seal the two example windows plus a normal window')
    cli('open-window', str(EXAMPLES / 'window-early.json'))
    cli('open-window', str(EXAMPLES / 'window-late.json'))
    normal_settings = write_fixture('window-normal.json', {
        'name': 'normal', 'horizon': 4, 'threshold': '3/10', 'minimum': 4})
    cli('open-window', str(normal_settings))

    normal_rows = []
    for i in range(6):  # six confirmed ready exactly at the age-4 checkpoint
        normal_rows.append({'id': f'normal-ready-{i}', 'start': 1000 + i * 1000,
                            'end': 1000 + i * 1000 + 4, 'outcome': 'ready'})
    for i in range(2):  # two later successes at age 8
        normal_rows.append({'id': f'normal-late-{i}', 'start': 9000 + i * 1000,
                            'end': 9000 + i * 1000 + 8, 'outcome': 'ready'})
    normal_obs = write_fixture('normal-observations.json', normal_rows)

    cli('record', 'early', str(EXAMPLES / 'early.json'))
    cli('record', 'late', str(EXAMPLES / 'late.json'))
    cli('record', 'normal', str(normal_obs))
    seal_early = cli('seal', 'early')
    seal_late = cli('seal', 'late')
    seal_normal = cli('seal', 'normal')
    check('early sealed with 8 attempts', seal_early['attempts'] == 8 and seal_early['sealed'])
    check('late sealed with 8 attempts', seal_late['attempts'] == 8 and seal_late['sealed'])
    check('normal sealed with 8 attempts', seal_normal['attempts'] == 8 and seal_normal['sealed'])

    # ------------------------------------------- old reports reproduce trap
    section('3. Old reports look identical and both look ready')
    old_early = cli('report', 'early')
    old_late = cli('report', 'late')
    old_compare = cli('compare', 'early', 'late')
    check('old completed latencies match', old_early['completed_ages'] == old_late['completed_ages']
          == [4, 4, 8, 8])
    check('old endpoint totals match', old_early['endpoint_counts'] == old_late['endpoint_counts']
          == {'ready': 4, 'revoked': 2, 'watch-stop': 2})
    check('old dashboard estimate is 1/3 for both',
          old_early['ready_estimate'] == old_late['ready_estimate'] == '1/3')
    check('old dashboard marks both threshold met',
          old_early['threshold_met'] is True and old_late['threshold_met'] is True)
    check('compare lists the dashboard fields as equal',
          'ready_estimate' in old_compare['equal'] and 'endpoint_counts' in old_compare['equal'])

    # ------------------------------------------------- new diagnosis contrast
    section('4. New evidence diagnosis separates late (keep) from early (handback)')
    diag_late = cli('diagnose', 'late')
    diag_early = cli('diagnose', 'early')
    contrast = cli('compare-diagnosis', 'early', 'late')['contrast']

    check('late status supported', diag_late['status'] == 'supported', diag_late['pending_reasons'])
    check('late adopts observation age 4', diag_late['observation_window']['adopted_age'] == 4)
    check('late estimate is 2/6 = 1/3 on resolved evidence', diag_late['estimate'] == '1/3',
          diag_late['estimate'])
    check('late reaches the 3/10 threshold', diag_late['threshold'] == '3/10'
          and diag_late['threshold_met'] is True and diag_late['margin'] == '1/30')
    check('late disposition is keep-cold-start', diag_late['disposition'] == 'keep-cold-start')
    check('late evidence is pinned to the sealed fingerprint', diag_late['evidence']['pinned'] is True)
    check('late classes: 2 ready@4, 2 early budget stops',
          diag_late['evidence_classes']['ready_by_checkpoint'] == 2
          and diag_late['evidence_classes']['watch_stopped_before_checkpoint'] == 2
          and diag_late['evidence_classes']['revoked_before_checkpoint'] == 0)
    check('early status supported', diag_early['status'] == 'supported', diag_early['pending_reasons'])
    check('early estimate is 2/8 = 1/4', diag_early['estimate'] == '1/4', diag_early['estimate'])
    check('early is below 3/10 (short 1/20)', diag_early['threshold_met'] is False
          and diag_early['margin'] == '-1/20')
    check('early disposition is hand-back-slot', diag_early['disposition'] == 'hand-back-slot')
    check('early classes: 2 revocations before checkpoint',
          diag_early['evidence_classes']['revoked_before_checkpoint'] == 2
          and diag_early['evidence_classes']['watch_stopped_before_checkpoint'] == 0)
    check('compare-diagnosis shows the new verdict differs while legacy is equal',
          contrast['new_verdict_differs'] is True and contrast['legacy_dashboard_equal'] is True
          and contrast['dispositions'] == {'early': 'hand-back-slot', 'late': 'keep-cold-start'})
    check('both verdicts read back observation window, estimate, threshold and basis',
          all(d.get('basis') and d.get('threshold') and d.get('observation_window')
              and d.get('disposition') for d in (diag_late, diag_early)))

    # --------------------------------------------- ordinary keep path + score
    section('5. Ordinary keep-path window publishes and predicts 2,4 -> 9/4')
    diag_normal = cli('diagnose', 'normal')
    check('normal diagnosis passes 3/10 with 6/8 ready at age 4',
          diag_normal['threshold_met'] is True and diag_normal['estimate'] == '3/4',
          diag_normal.get('estimate'))
    launch_late_doc = write_fixture('launch-late.json', {
        'job': 'vision-late', 'build': 'vision-r4', 'attempt': 'late-try-1',
        'slot': 'bronze', 'pages': 3})
    late_launch = cli('launch', str(launch_late_doc))
    check('keep-track attempt starts on bronze with 3/4 pages',
          late_launch['slot'] == 'bronze' and late_launch['pages'] == 3 and late_launch['epoch'] == 1)
    progressed = cli('progress', 'late-try-1', '4')
    check('cache progress records 4/4 pages', progressed['pages'] == 4)
    late_receipt_path = write_fixture('late-try1-ready.json', {
        'id': 'vision-late-ready', 'attempt': 'late-try-1', 'slot': 'bronze',
        'epoch': late_launch['epoch'], 'build': 'vision-r4', 'digest': digest, 'pages': 4})
    late_accept = cli('receive-ready', str(late_receipt_path))
    check('keep-track receipt accepted', late_accept['disposition'] == 'accepted'
          and late_accept['phase'] == 'received')
    cli('mount', 'vision-late-ready')
    late_score = cli('invoke', 'vision-late', '2,4')
    check('keep-track prediction [2,4] = 9/4 on bronze/late-try-1',
          late_score['output']['value'] == '9/4' and late_score['slot'] == 'bronze'
          and late_score['attempt'] == 'late-try-1', late_score)

    demo = cli('demo')
    check('shipped demo still completes and scores 9/4 via its moved attempt',
          demo['prediction']['output']['value'] == '9/4' and demo['prediction']['attempt'] == 'try-2')

    # --------------------------------------- early chain: launch + triage
    section('6. early window: launch vision/try-1 on copper, run triage transfer')
    try1_launch = cli('launch', str(EXAMPLES / 'launch.json'))
    check('vision/try-1 occupies copper at epoch 1 with 3/4 pages',
          try1_launch['name'] == 'try-1' and try1_launch['slot'] == 'copper'
          and try1_launch['epoch'] == 1 and try1_launch['pages'] == 3)
    triage = cli('triage', str(EXAMPLES / 'transfer.json'))
    check('triage action is hand-back-slot', triage['action'] == 'hand-back-slot', triage.get('action'))
    check('triage cited the failing early verdict',
          triage['diagnosis']['window']['name'] == 'early'
          and triage['diagnosis']['threshold_met'] is False)
    handback = triage['handback']
    check('transfer applied once, copper lease released',
          handback['duplicate'] is False and handback['released']['slot'] == 'copper'
          and handback['released']['available'] is True)
    replacement = handback['replacement']
    check('try-2 resumes 3 pages on indigo as child of try-1',
          replacement['name'] == 'try-2' and replacement['slot'] == 'indigo'
          and replacement['pages'] == 3 and replacement['parent'] == 'try-1'
          and replacement['phase'] == 'warming')
    saved_move = cli('show-handback', 'withdraw-1')
    check('handback document persisted with sealed evidence fingerprint',
          saved_move['request']['id'] == 'withdraw-1' and saved_move['request']['window'] == 'early'
          and saved_move['evidence'] == seal_early['digest']
          and saved_move['snapshot']['pages'] == 3 and saved_move['replacement']['name'] == 'try-2')
    job_view = cli('job', 'vision')
    phases = {row['name']: row['phase'] for row in job_view['attempts']}
    check('try-1 retired and try-2 active for vision',
          phases.get('try-1') == 'retired' and phases.get('try-2') == 'warming'
          and job_view['job']['active'] == 'try-2' and job_view['job']['phase'] == 'warming')
    fleet_after = {slot['name']: slot for slot in cli('fleet')['slots']}
    check('copper is genuinely free and indigo carries try-2',
          fleet_after['copper']['available'] is True and fleet_after['copper']['attempt'] is None
          and fleet_after['indigo']['attempt'] == 'try-2')
    check('lease ledger verifies against slot state', cli('verify-fleet')['matching'] is True)

    # ------------------------------ copper can accept another job; defer path
    section('7. Copper accepts another job and a defer/queue result persists')
    check_launch_doc = write_fixture('launch-check.json', {
        'job': 'copper-check', 'build': 'vision-r4', 'attempt': 'check-1',
        'slot': 'copper', 'pages': 0})
    check_launch = cli('launch', str(check_launch_doc))
    check('another job really claims copper (epoch advances to 2)',
          check_launch['slot'] == 'copper' and check_launch['epoch'] == 2
          and check_launch['name'] == 'check-1', check_launch)
    fleet_check = {slot['name']: slot for slot in cli('fleet')['slots']}
    check('fleet shows copper occupied by check-1', fleet_check['copper']['attempt'] == 'check-1')
    defer_doc = write_fixture('copper-check-defer.json', {
        'id': 'copper-check-defer', 'job': 'copper-check', 'window': 'early', 'mode': 'defer'})
    defer_result = cli('handback', str(defer_doc))
    check('defer releases copper and stores a queue serial',
          defer_result['request']['mode'] == 'defer' and defer_result['replacement'] is None
          and defer_result['released']['available'] is True and defer_result['queue_serial'] >= 1)
    queue_rows = cli('queue')
    check('pending queue contains copper-check',
          any(row['job'] == 'copper-check' and row['prior'] == 'check-1' and row['next'] is None
              for row in queue_rows), queue_rows)
    position = cli('queue-position', 'copper-check')
    check('queue position is readable', position['queued'] is True and position['position'] == 1)
    fleet_final = {slot['name']: slot for slot in cli('fleet')['slots']}
    check('copper is free again after the defer', fleet_final['copper']['available'] is True)

    # --------------------------------------------- new attempt publishes route
    section('8. Legitimate try-2 receipt publishes and serves the probe')
    try2_receipt = write_fixture('try2-ready.json', {
        'id': 'vision-try2-ready', 'attempt': replacement['name'], 'slot': replacement['slot'],
        'epoch': replacement['epoch'], 'build': 'vision-r4', 'digest': digest, 'pages': 4})
    try2_accept = cli('receive-ready', str(try2_receipt))
    check('try-2 complete receipt accepted', try2_accept['disposition'] == 'accepted')
    cli('mount', 'vision-try2-ready')
    route_before_late = cli('route', 'vision')
    score = cli('invoke', 'vision', '2,4')
    check('route is the published try-2 on indigo',
          route_before_late['attempt'] == 'try-2' and route_before_late['slot'] == 'indigo'
          and route_before_late['report'] == 'vision-try2-ready')
    check('selected delivery strategy scores [2,4] = 9/4',
          score['output']['value'] == '9/4' and score['attempt'] == 'try-2'
          and score['slot'] == 'indigo', score)

    # ------------------------------------------------------- late try-1 receipt
    section('9. Late try-1 ready receipt after copper handback is quarantined')
    stale_receipt = write_fixture('try1-late.json', {
        'id': 'vision-try1-late', 'attempt': 'try-1', 'slot': 'copper',
        'epoch': try1_launch['epoch'], 'build': 'vision-r4', 'digest': digest, 'pages': 4})
    stale_accept = cli('receive-ready', str(stale_receipt))
    check('valid-but-late try-1 receipt is quarantined, not accepted',
          stale_accept['phase'] == 'quarantined'
          and stale_accept['disposition'] == 'quarantined-stale'
          and stale_accept['publishable'] is False
          and stale_accept['duplicate'] is False, stale_accept)
    disposition = cli('disposition', 'vision-try1-late')
    check('disposition is readable from a fresh CLI process with full receipt',
          disposition['report']['id'] == 'vision-try1-late'
          and disposition['report']['attempt'] == 'try-1'
          and disposition['report']['slot'] == 'copper'
          and disposition['report']['epoch'] == 1 and disposition['report']['pages'] == 4
          and disposition['reason'] == 'stale-attempt-out-of-service'
          and disposition['detail']['service_state']['attempt_phase'] == 'retired'
          and disposition['detail']['service_state']['job_active'] == 'try-2')
    disp_list = cli('dispositions', '--attempt', 'try-1')
    check('dispositions ledger lists the try-1 boundary record',
          disp_list['count'] == 1 and disp_list['dispositions'][0]['report']['id'] == 'vision-try1-late')
    route_after = cli('route', 'vision')
    score_after = cli('invoke', 'vision', '2,4')
    check('route was not restored to try-1 and still scores 9/4 via try-2',
          route_after['attempt'] == 'try-2' and route_after['report'] == 'vision-try2-ready'
          and score_after['output']['value'] == '9/4', route_after)
    mount_stale = cli('mount', 'vision-try1-late', expect=2)
    check('mounting the quarantined old report is rejected (absent from reports)',
          isinstance(mount_stale, dict) and 'absent' in mount_stale.get('error', ''), mount_stale)
    try1_receipts = cli('receipts', 'try-1')
    check('try-1 has no published/accepted reports row', try1_receipts == [], try1_receipts)
    changes = cli('changes', '--subject', 'try-1', '--limit', '50')
    check('audit journal retains receipt-disposition for try-1',
          any(e['action'] == 'receipt-disposition'
              and e['payload']['report']['id'] == 'vision-try1-late' for e in changes['entries']),
          [e['action'] for e in changes['entries']])

    # --------------------------------------------- replay / conflict protection
    section('10. Replay and conflicting re-delivery cannot overwrite evidence')
    replay = cli('receive-ready', str(stale_receipt))
    check('identical late receipt replay is idempotent as quarantined',
          replay['duplicate'] is True and replay['disposition'] == 'quarantined-stale')
    conflict_path = write_fixture('try1-late-conflict.json',
                                  {**json.loads(stale_receipt.read_text(encoding='utf-8')),
                                   'pages': 3})
    conflict_error = cli('receive-ready', str(conflict_path), expect=2)
    check('conflicting re-delivery of the disposed receipt is rejected',
          isinstance(conflict_error, dict) and 'differently' in conflict_error.get('error', ''),
          conflict_error)
    stored_pages = cli('disposition', 'vision-try1-late')['report']['pages']
    check('original disposition evidence was not overwritten (pages still 4)', stored_pages == 4)

    # ----------------------------------------------------------------- report
    section('SUMMARY')
    print(f'checks run: {CHECKS}, failures: {len(FAILURES)}')
    print(f'persistent verification database: {DB}')
    print('inspect the retained late-receipt disposition with:')
    print(f'  PYTHONPATH=src python3 -m warmhold --db {DB} disposition vision-try1-late')
    if FAILURES:
        print('\nFAILED CHECKS:')
        for item in FAILURES:
            print(f'  - {item}')
        return 1
    print('\nALL CHAIN CHECKS PASSED')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
