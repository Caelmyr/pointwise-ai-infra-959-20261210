"""Parsed observations with one clock origin per attempt."""
from dataclasses import dataclass

from ..vault.contracts import BadInput, exact_keys, integer, token


OUTCOMES = ('ready', 'revoked', 'watch-stop')
MAX_TIME = 10**17


@dataclass(frozen=True)
class Observation:
    id: str
    start: int
    end: int
    outcome: str

    @classmethod
    def parse(cls, body):
        exact_keys(body, ('id', 'start', 'end', 'outcome'))
        start = integer(body['start'], 'start', 0, MAX_TIME - 1)
        end = integer(body['end'], 'end', start + 1, MAX_TIME)
        event = body['outcome']
        if event not in OUTCOMES:
            raise BadInput('outcome must be ready, revoked or watch-stop')
        return cls(token(body['id'], 'attempt'), start, end, event)

    @property
    def age(self):
        return self.end - self.start

    def as_dict(self):
        return dict(id=self.id, start=self.start, end=self.end, outcome=self.outcome)

    def summary_row(self):
        return dict(id=self.id, age=self.age, outcome=self.outcome)


@dataclass(frozen=True)
class Span:
    lower: int
    upper: int

    @classmethod
    def parse(cls, lower, upper):
        start = integer(lower, 'minimum age', 1, MAX_TIME)
        return cls(start, integer(upper, 'maximum age', start, MAX_TIME))

    def covers(self, observation):
        return self.lower <= observation.age <= self.upper
