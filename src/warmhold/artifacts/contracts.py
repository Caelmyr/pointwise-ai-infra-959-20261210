"""Build manifests and exact local probe values."""
from dataclasses import dataclass
from fractions import Fraction

from ..vault.contracts import BadInput, exact_keys, fingerprint, integer, number, token


def vector(value, field, size=None):
    if not isinstance(value, list) or not 1 <= len(value) <= 16:
        raise BadInput(f'{field} requires one to sixteen values')
    if size is not None and len(value) != size:
        raise BadInput(f'{field} requires {size} values')
    return tuple(number(item, field) for item in value)


@dataclass(frozen=True)
class Build:
    name: str
    memory: int
    total_pages: int
    weights: tuple[Fraction, ...]
    intercept: Fraction

    @classmethod
    def parse(cls, value):
        exact_keys(value, ('name', 'memory', 'total_pages', 'weights', 'intercept'))
        return cls(token(value['name'], 'build'), integer(value['memory'], 'memory', 1, 1048576),
                   integer(value['total_pages'], 'total_pages', 1, 1024),
                   vector(value['weights'], 'weights'), number(value['intercept'], 'intercept'))

    @classmethod
    def stored(cls, value):
        return cls(value['name'], value['memory'], value['total_pages'],
                   tuple(map(Fraction, value['weights'])), Fraction(value['intercept']))

    def fields(self):
        return dict(name=self.name, memory=self.memory, total_pages=self.total_pages,
                    weights=list(map(str, self.weights)), intercept=str(self.intercept))

    @property
    def digest(self):
        return fingerprint(self.fields())

    def as_dict(self):
        return dict(**self.fields(), digest=self.digest)
