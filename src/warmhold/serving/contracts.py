"""Worker receipt and the route loaded from it."""
from dataclasses import dataclass

from ..vault.contracts import BadInput, exact_keys, integer, token


def digest(value):
    if not isinstance(value, str) or len(value) != 64 or any(ch not in '0123456789abcdef' for ch in value):
        raise BadInput('digest must contain 64 lowercase hexadecimal characters')
    return value


@dataclass(frozen=True)
class WorkerReport:
    id: str
    attempt: str
    slot: str
    epoch: int
    build: str
    digest: str
    pages: int

    @classmethod
    def parse(cls, body):
        exact_keys(body, ('id', 'attempt', 'slot', 'epoch', 'build', 'digest', 'pages'))
        return cls(token(body['id'], 'report'), token(body['attempt'], 'attempt'), token(body['slot'], 'slot'),
                   integer(body['epoch'], 'epoch', 1, 10**12), token(body['build'], 'build'),
                   digest(body['digest']), integer(body['pages'], 'pages', 0, 1024))

    def as_dict(self):
        return dict(id=self.id, attempt=self.attempt, slot=self.slot, epoch=self.epoch,
                    build=self.build, digest=self.digest, pages=self.pages)


@dataclass(frozen=True)
class Mount:
    job: str
    report: str
    attempt: str
    build: str
    slot: str
    epoch: int

    def as_dict(self):
        return dict(job=self.job, report=self.report, attempt=self.attempt, build=self.build,
                    slot=self.slot, epoch=self.epoch)
