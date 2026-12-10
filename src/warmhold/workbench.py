"""Isolated operator demo and repeatable workload probes."""
from pathlib import Path
import random
import statistics
import tempfile
import time
import tracemalloc

from .vault.contracts import integer
from .operations import Runtime


MODEL = dict(name='vision-r4', memory=8, total_pages=4, weights=['2', '-1/2'], intercept='1/4')


def samples(seed, count):
    rng = random.Random(seed)
    return [dict(id=f'obs-{i:04}', start=index, end=index + rng.randint(1, 10),
                 outcome=('ready', 'revoked', 'watch-stop')[i % 3])
            for i, index in enumerate(rng.randrange(100, 100000) for _ in range(count))]


def demonstration():
    with tempfile.TemporaryDirectory(prefix='warmhold-demo-') as temp:
        desk = Runtime(Path(temp) / 'demo.sqlite')
        build = desk.run('add-build', MODEL)
        desk.run('add-slot', dict(name='copper', pool='surge', memory=12))
        desk.run('add-slot', dict(name='indigo', pool='standby', memory=12))
        desk.run('open-window', dict(name='morning', horizon=4, threshold='3/10', minimum=2))
        desk.run('record', 'morning', samples(45, 8))
        desk.run('seal', 'morning')
        desk.run('launch', dict(job='vision', build=build['name'], attempt='try-1', slot='copper', pages=3))
        moved = desk.run('handback', dict(id='morning-shift', job='vision', window='morning', mode='transfer',
                                          next_attempt='try-2', destination='indigo'))
        new = moved['replacement']
        desk.run('receive-ready', dict(id='warm-result', attempt=new['name'], slot=new['slot'], epoch=new['epoch'],
                                       build=build['name'], digest=build['digest'], pages=4))
        desk.run('mount', 'warm-result')
        return dict(review=desk.run('report', 'morning'), handback=moved, fleet=desk.run('fleet'),
                    prediction=desk.run('invoke', 'vision', ['2', '4']))


def benchmark(repeats):
    integer(repeats, 'repeats', 1, 100)
    with tempfile.TemporaryDirectory(prefix='warmhold-bench-') as temp:
        desk = Runtime(Path(temp) / 'bench.sqlite')
        desk.run('open-window', dict(name='bench', horizon=4, threshold='3/10', minimum=1))
        desk.run('record', 'bench', samples(30, 512))
        times = []
        tracemalloc.start()
        try:
            for _ in range(repeats):
                begin = time.perf_counter()
                desk.run('report', 'bench')
                times.append(time.perf_counter() - begin)
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        return dict(repeats=repeats, rows=512, latency_ms=statistics.mean(times) * 1000,
                    p95_ms=sorted(times)[(95 * repeats + 99) // 100 - 1] * 1000,
                    samples_per_second=512 * repeats / sum(times), peak_bytes=peak)


def fuzz(seed, cases):
    integer(cases, 'cases', 1, 800)
    rng = random.Random(seed)
    with tempfile.TemporaryDirectory(prefix='warmhold-fuzz-') as temp:
        desk = Runtime(Path(temp) / 'fuzz.sqlite')
        for index in range(cases):
            keys = f'p{index}', f'q{index}'
            for name in keys:
                desk.run('open-window', dict(name=name, horizon=4, threshold='3/10', minimum=1))
            batch = samples(rng.randrange(1000000), rng.randint(1, 20))
            desk.run('record', keys[0], batch)
            rng.shuffle(batch)
            width = rng.randint(1, 7)
            for offset in range(0, len(batch), width):
                group = batch[offset:offset + width]
                desk.run('record', keys[1], [*group, group[0]])
            compared = desk.run('compare', *keys)
            if compared['different']:
                raise AssertionError(f'order or replay changed dashboard, seed {seed} case {index}')
    return dict(seed=seed, cases=cases, status='ok')
