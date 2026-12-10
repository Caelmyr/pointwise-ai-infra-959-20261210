# Warmhold

Warmhold is a local operations desk for inference-model prewarm. It freezes historical observations, shows readiness reports, returns GPU slots, tracks deferred work and publishes a small local model for use by a prediction probe.

## Run with Python 3.11

```sh
export PYTHONPATH=src
export PYTHONDONTWRITEBYTECODE=1
python3 -m warmhold demo
python3 -m warmhold bench --repeat 5
python3 -m warmhold fuzz --seed 42 --cases 50
python3 -m unittest discover -s tests -p 'test_*.py' -v
```

The demo creates an isolated journal, records a review window and transfers a live prewarm to a standby slot. It then mounts the received model and executes a local probe. The device catalogue simulates slot ownership and uses real on-disk transactions. No GPU is needed.

## Inspect a retained review window

Use `--db` before the command to pick a database. The default database is `state/warmhold.sqlite`.

```sh
python3 -m warmhold open-window examples/window-early.json
python3 -m warmhold record early examples/early.json
python3 -m warmhold seal early
python3 -m warmhold report early
python3 -m warmhold signed-report early
```

To work a handback, register the device and model manifests from `examples`, then run `launch` with the launch document. `handback` takes a sealed window and a manual transfer or defer request. `show-handback`, `fleet`, `lease-history` and `queue` confirm the applied change. `receive-ready` ingests a worker's completed artifact report. `mount` installs the selected report and `invoke` queries the installed route.

## Diagnosis chain and the two sealed windows

The shipped `examples/window-early.json` and `examples/window-late.json` share `horizon=4`, `threshold=3/10`, `minimum=8`, and their observation files have identical ready latencies `[4,4,8,8]`, identical outcome totals (4 ready / 2 revoked / 2 watch-stop) and the same old dashboard estimate `1/3` at age 4, so the legacy `report`/`compare` cannot separate them. The semantics-aware diagnosis can:

```sh
export PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1
python3 -m warmhold --db state/warmhold.sqlite open-window examples/window-early.json
python3 -m warmhold --db state/warmhold.sqlite open-window examples/window-late.json
python3 -m warmhold --db state/warmhold.sqlite record early examples/early.json
python3 -m warmhold --db state/warmhold.sqlite record late  examples/late.json
python3 -m warmhold --db state/warmhold.sqlite seal early
python3 -m warmhold --db state/warmhold.sqlite seal late
python3 -m warmhold --db state/warmhold.sqlite diagnose late     # 1/3 >= 3/10 -> keep-cold-start
python3 -m warmhold --db state/warmhold.sqlite diagnose early    # 1/4 <  3/10 -> hand-back-slot
python3 -m warmhold --db state/warmhold.sqlite compare-diagnosis early late
```

For `late`, the two age-2 records are budget `watch-stop`s (censored before the checkpoint): the resolved base is 6 attempts with 2 confirmed ready by age 4 → `2/6 = 1/3`, margin `1/30` over `3/10`, so the original cold start may be kept and its current receipt published. For `early`, the age-2 records are definitive `revoked`s: all 8 attempts resolve at the checkpoint and only 2 were ready by age 4 → `2/8 = 1/4`, short by `1/20`, so `copper` must be handed back.

### Default delivery strategy: transfer the 3 cached pages to `indigo`

The default chain uses `examples/transfer.json` (`mode=transfer`, `next_attempt=try-2`, `destination=indigo`) through the new `triage` entrypoint, which diagnoses `early`, observes the miss, and applies the existing atomic handback:

```sh
python3 -m warmhold --db state/warmhold.sqlite add-slot examples/copper.json
python3 -m warmhold --db state/warmhold.sqlite add-slot examples/indigo.json
python3 -m warmhold --db state/warmhold.sqlite add-build examples/model.json
python3 -m warmhold --db state/warmhold.sqlite launch examples/launch.json   # vision/try-1 on copper, 3/4 pages
python3 -m warmhold --db state/warmhold.sqlite triage examples/transfer.json
python3 -m warmhold --db state/warmhold.sqlite fleet                        # copper free; indigo carries try-2 at 3 pages
```

Trade-off: transferring resumes the portable, fingerprint-bound snapshot of the 3 already-cached pages under `try-2` on the standby slot, so only the missing page and validation remain before the model is ready; the cost is occupying the spare `indigo` slot for the replacement. The alternative (`examples/defer.json`, `mode=defer`) keeps `indigo` free, retires `try-1`, returns `vision` to the persistent delayed queue and re-warms from 0 pages after `dispatch`; both paths release `copper` atomically and persist the slot state and move/queue result. The transfer path is the default here because `indigo` (12 GB) fits `vision-r4` (8 GB) and the three cached pages are real, validated progress worth preserving.

After `try-2`'s complete report is received (`pages=4`, matching digest/epoch), `mount` it and score the probe; `invoke vision 2,4` returns `9/4` because `2*2 + (-1/2)*4 + 1/4 = 9/4`.

### The appended late-receipt boundary

After `copper` is released, its original process may still deliver a valid `try-1` ready report (correct build digest, registered `copper`/epoch 1 and 4 pages). `receive-ready` then quarantines it with a durable disposition instead of publishing it:

```sh
python3 -m warmhold --db state/warmhold.sqlite disposition vision-try1-late
python3 -m warmhold --db state/warmhold.sqlite dispositions --attempt try-1
python3 -m warmhold --db state/warmhold.sqlite route vision             # still try-2 on indigo
python3 -m warmhold --db state/warmhold.sqlite invoke vision 2,4       # still 9/4
```

The old report is absent from `reports`, so `mount vision-try1-late` is rejected; restarting the process does not lose the disposition. The legitimate `try-2` receipt remains publishable and serves the prediction.

### One-command repeatable verification

`scripts/verify_chain.py` rebuilds a fresh `state/verify-chain.sqlite` and runs 60 asserted CLI checks covering the ordinary keep-path window with a real `9/4` prediction, the old-vs-new two-window contrast, the `early` triage transfer, `copper` re-acceptance plus a defer queue entry, the `try-2` publication and probe, and the late `try-1` quarantine/restart/conflict boundary:

```sh
python3 scripts/verify_chain.py
```

The script drives the real CLI in a fresh process per step (so restart durability is exercised throughout) and leaves the database and the retained disposition under `state/` for inspection. The new behavior is also covered by `tests/test_diagnosis.py` and `tests/test_stale_receipt.py`.

## HTTP

```sh
python3 -m warmhold serve --port 20370
```

Use `GET /healthz` and `GET /routes` for discovery. `GET /report?name=early`, `GET /diagnose?name=late`, `GET /compare-diagnosis?left=early&right=late`, `GET /disposition?name=vision-try1-late`, `GET /dispositions?attempt=try-1`, `POST /triage` (the handback document), `GET /fleet`, `POST /handback`, `POST /ready`, `POST /mount` and `POST /invoke` share the CLI's storage. The curl equivalents of the three headline checks are:

```sh
curl -s 'http://127.0.0.1:20370/diagnose?name=late' | python3 -m json.tool   # threshold_met true
curl -s 'http://127.0.0.1:20370/diagnose?name=early' | python3 -m json.tool  # threshold_met false
curl -s -X POST http://127.0.0.1:20370/triage -H 'Content-Type: application/json' \
  --data @examples/transfer.json
```

[Operator interface](docs/SPEC.md) gives request shapes and [Storage design](docs/DESIGN.md) describes the durable state.

## Compose

```sh
docker compose up --build
```

Compose publishes the local service on port 20370 and stores the database in a named volume.
