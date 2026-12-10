"""Live attempts and manual resource handback requests."""
from dataclasses import dataclass

from ..fleet.contracts import Lease
from ..vault.contracts import BadInput, exact_keys, token


@dataclass(frozen=True)
class Attempt:
    name: str
    job: str
    slot: str
    epoch: int
    pages: int
    parent: str | None
    phase: str

    def as_dict(self):
        return dict(name=self.name, job=self.job, slot=self.slot, epoch=self.epoch,
                    pages=self.pages, parent=self.parent, phase=self.phase)

    @property
    def lease(self):
        return Lease(self.slot, self.epoch, self.name)


@dataclass(frozen=True)
class Handback:
    id: str
    job: str
    window: str
    mode: str
    next_attempt: str | None
    destination: str | None

    @classmethod
    def parse(cls, body):
        exact_keys(body, ('id', 'job', 'window', 'mode'), ('next_attempt', 'destination'))
        mode = body['mode']
        if mode == 'transfer':
            future = token(body.get('next_attempt'), 'replacement attempt')
            destination = token(body.get('destination'), 'destination')
        elif mode == 'defer' and not {'next_attempt', 'destination'} & body.keys():
            future = destination = None
        else:
            raise BadInput('handback requires transfer with a destination and replacement, or defer')
        return cls(token(body['id'], 'handback'), token(body['job'], 'job'), token(body['window'], 'window'),
                   mode, future, destination)

    def as_dict(self):
        return dict(id=self.id, job=self.job, window=self.window, mode=self.mode,
                    next_attempt=self.next_attempt, destination=self.destination)
