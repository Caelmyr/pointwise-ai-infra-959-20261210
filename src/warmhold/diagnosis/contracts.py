"""Request shape for the diagnose-then-dispose operator chain."""
from dataclasses import dataclass

from ..scheduler.contracts import Handback
from ..telemetry.contracts import MAX_TIME
from ..vault.contracts import BadInput, exact_keys, integer


@dataclass(frozen=True)
class TriageRequest:
    """A handback document plus an optional explicit checkpoint age."""

    handback: Handback
    age: int | None = None

    @classmethod
    def parse(cls, body):
        if not isinstance(body, dict):
            raise BadInput('triage request must be a JSON object')
        exact_keys(body, ('id', 'job', 'window', 'mode'), ('next_attempt', 'destination', 'age'))
        age = body.get('age')
        if age is not None:
            age = integer(age, 'age', 1, MAX_TIME)
        handback_body = {key: value for key, value in body.items() if key != 'age'}
        return cls(Handback.parse(handback_body), age)

    def handback_document(self):
        return self.handback.as_dict()

    def summary(self):
        return dict(**self.handback.as_dict(), age=self.age)
