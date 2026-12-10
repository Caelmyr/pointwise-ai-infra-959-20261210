"""Physical slot declaration and a specific occupant's lease."""
from dataclasses import dataclass

from ..vault.contracts import BadInput, exact_keys, integer, token


POOLS = ('surge', 'standby', 'regular')


@dataclass(frozen=True)
class Slot:
    name: str
    pool: str
    memory: int
    epoch: int = 0
    attempt: str | None = None

    def as_dict(self):
        return dict(name=self.name, pool=self.pool, memory=self.memory,
                    epoch=self.epoch, attempt=self.attempt, available=self.attempt is None)

    @classmethod
    def declare(cls, info):
        exact_keys(info, ('name', 'pool', 'memory'))
        name = token(info['name'], 'slot')
        if info['pool'] not in POOLS:
            raise BadInput('pool must be surge, standby or regular')
        return cls(name, info['pool'], integer(info['memory'], 'memory', 1, 1048576))

    @classmethod
    def from_row(cls, row):
        return cls(row['name'], row['pool'], row['memory'], row['epoch'], row['attempt'])


@dataclass(frozen=True)
class Lease:
    slot: str
    epoch: int
    attempt: str

    def as_dict(self):
        return dict(slot=self.slot, epoch=self.epoch, attempt=self.attempt)

    def aliases(self, slot):
        return self.slot == slot.name and self.epoch == slot.epoch and self.attempt == slot.attempt


def pool_name(value):
    if value not in POOLS:
        raise BadInput(f'unknown device pool {value}')
    return value
