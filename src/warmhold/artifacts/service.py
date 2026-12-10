"""Immutable build catalog and small local execution harness."""
import json

from ..vault.contracts import StateConflict, integer, token
from .contracts import Build
from .model import baseline_probes, batch_probe, comparison, evaluate, pack, probe_contract, unpack


def get(desk, name):
    token(name, 'build')
    item = desk.one('SELECT * FROM builds WHERE name=?', (name,), missing=f'build {name} is absent')
    artifact = Build.stored(json.loads(item['payload']))
    if artifact.digest != item['digest']:
        raise StateConflict(f'build {name} failed its stored digest check')
    return artifact


def store(desk, raw):
    build = Build.parse(raw)
    prior = desk.one('SELECT digest FROM builds WHERE name=?', (build.name,))
    if prior is not None:
        if prior['digest'] != build.digest:
            raise StateConflict(f'build {build.name} already refers to another artifact')
        return dict(**get(desk, build.name).as_dict(), duplicate=True)
    desk.sql('INSERT INTO builds(name,digest,payload) VALUES(?,?,?)',
             (build.name, build.digest, json.dumps(build.fields(), sort_keys=True)))
    desk.record('build-registered', build.name, build.as_dict())
    return dict(**build.as_dict(), duplicate=False)


def list_builds(desk):
    rows = desk.all('SELECT name FROM builds ORDER BY name')
    return [get(desk, row['name']).as_dict() for row in rows]


def read_build(desk, name):
    return get(desk, name).as_dict()


def probes(desk, name):
    return baseline_probes(get(desk, name))


def run_probe(desk, name, values):
    active = get(desk, name)
    return dict(build=active.name, digest=active.digest, **evaluate(active, values))


def make_snapshot(build, source, pages):
    return pack(build, source, pages).as_dict()


def restore_snapshot(build, payload):
    return unpack(build, payload)


def compare_builds(desk, before, after):
    source = get(desk, before)
    replacement = get(desk, after)
    return dict(before=source.as_dict(), after=replacement.as_dict(), **comparison(source, replacement))


def manifest_fit(desk, name, memory, pages):
    build = get(desk, name)
    memory = integer(memory, 'memory', 1, 1048576)
    pages = integer(pages, 'pages', 0, 1024)
    return dict(build=name, memory=memory, fits=build.memory <= memory, headroom=memory - build.memory,
                pages=pages, compatible_cache_size=pages <= build.total_pages,
                missing_pages=max(0, build.total_pages - pages))


def probe_batch(desk, name, rows):
    build = get(desk, name)
    return dict(build=name, digest=build.digest, **batch_probe(build, rows))


def verify_probes(desk, name, cases):
    artifact = get(desk, name)
    return dict(build=artifact.name, digest=artifact.digest, **probe_contract(artifact, cases))


def cache_snapshot_info(desk, name, raw):
    build = get(desk, name)
    pages = restore_snapshot(build, raw)
    return dict(build=name, source=raw['source'], snapshot=raw['snapshot'], pages=pages,
                remaining=build.total_pages - pages, complete=pages == build.total_pages)
