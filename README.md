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

## HTTP

```sh
python3 -m warmhold serve --port 20370
```

Use `GET /healthz` and `GET /routes` for discovery. `GET /report?name=early`, `GET /fleet`, `POST /handback`, `POST /ready`, `POST /mount` and `POST /invoke` share the CLI's storage. [Operator interface](docs/SPEC.md) gives request shapes and [Storage design](docs/DESIGN.md) describes the durable state.

## Compose

```sh
docker compose up --build
```

Compose publishes the local service on port 20370 and stores the database in a named volume.
