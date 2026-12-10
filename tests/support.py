"""Small model and independent temporary allocator for tests."""
from pathlib import Path
import tempfile
import unittest

from warmhold.operations import Runtime


BUILD = dict(name='vision-r4', memory=8, total_pages=4, weights=['2', '-1/2'], intercept='1/4')


def window(name='morning', horizon=4, minimum=2, threshold='3/10'):
    return dict(name=name, horizon=horizon, minimum=minimum, threshold=threshold)


def row(name, age, outcome='ready', origin=0):
    return dict(id=name, start=origin, end=origin + age, outcome=outcome)


class DeskCase(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = Path(directory.name) / 'test.sqlite'
        self.runtime = Runtime(self.db)
        self.model = self.run_op('add-build', BUILD)
        self.run_op('add-slot', dict(name='copper', pool='surge', memory=12))
        self.run_op('add-slot', dict(name='indigo', pool='standby', memory=12))
        self.run_op('open-window', window())

    def run_op(self, op, *args, **kwargs):
        return self.runtime.run(op, *args, **kwargs)

    def seal(self):
        items = [row('past0', 2), row('past1', 6, 'watch-stop', 42)]
        self.run_op('record', 'morning', items)
        return self.run_op('seal', 'morning')

    def launch(self, job='vision', attempt='try-1', slot='copper', pages=3):
        return self.run_op('launch', dict(job=job, build=self.model['name'], attempt=attempt, slot=slot, pages=pages))

    def ready(self, job, tag='receipt', **changes):
        base = dict(id=tag, attempt=job['name'], slot=job['slot'], epoch=job['epoch'],
                    build=self.model['name'], digest=self.model['digest'], pages=self.model['total_pages'])
        return self.run_op('receive-ready', base | changes)

    def transfer(self, **changes):
        request = dict(id='move', job='vision', window='morning', mode='transfer',
                       next_attempt='try-2', destination='indigo') | changes
        return self.run_op('handback', request)
