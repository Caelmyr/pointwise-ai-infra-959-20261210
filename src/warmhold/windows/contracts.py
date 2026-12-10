"""Historical readiness review settings and pooled curve points."""
from dataclasses import dataclass
from fractions import Fraction

from ..telemetry.contracts import MAX_TIME
from ..vault.contracts import BadInput, exact_keys, integer, number, token


@dataclass(frozen=True)
class Window:
    name: str
    horizon: int
    threshold: Fraction
    minimum: int
    digest: str | None = None

    @classmethod
    def parse(cls, body):
        exact_keys(body, ('name', 'horizon', 'threshold', 'minimum'))
        threshold = number(body['threshold'], 'threshold')
        if not 0 < threshold <= 1:
            raise BadInput('threshold must be greater than zero and at most one')
        return cls(token(body['name'], 'window'), integer(body['horizon'], 'horizon', 1, MAX_TIME),
                   threshold, integer(body['minimum'], 'minimum', 1, 100000))

    @classmethod
    def decode(cls, raw):
        return cls(raw['name'], raw['horizon'], Fraction(raw['threshold']), raw['minimum'], raw['digest'])

    def spec(self):
        return dict(name=self.name, horizon=self.horizon, threshold=str(self.threshold), minimum=self.minimum)

    def as_dict(self):
        return dict(**self.spec(), digest=self.digest, sealed=self.digest is not None)


@dataclass(frozen=True)
class Point:
    age: int
    present: int
    finished: int
    endings: int
    ready: Fraction

    def as_dict(self):
        return dict(age=self.age, present=self.present, finished=self.finished, endings=self.endings,
                    ready=str(self.ready))
