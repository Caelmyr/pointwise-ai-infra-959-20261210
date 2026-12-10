"""Wire values shared by the runtime and operations desk."""
from dataclasses import dataclass
from fractions import Fraction
import hashlib
import json
import re


TOKEN = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}')
RATIONAL = re.compile(r'[+-]?\d+(?:/[0-9]+|\.[0-9]+)?')


class BadInput(ValueError):
    """Malformed operator input."""


class Absent(LookupError):
    """Unknown runtime ID."""


class StateConflict(ValueError):
    """The requested operation conflicts with another durable decision."""


def token(value, field):
    if not isinstance(value, str) or not TOKEN.fullmatch(value):
        raise BadInput(f'{field} must contain 1–64 identifier characters')
    return value


def integer(value, field, minimum, maximum):
    if type(value) is not int or not minimum <= value <= maximum:
        raise BadInput(f'{field} must be an integer between {minimum} and {maximum}')
    return value


def number(value, field):
    if type(value) is int and abs(value) <= 10**20:
        return Fraction(value)
    if isinstance(value, str) and len(value) < 45 and RATIONAL.fullmatch(value):
        try:
            return Fraction(value)
        except ZeroDivisionError as error:
            raise BadInput(f'{field} has a zero denominator') from error
    raise BadInput(f'{field} requires an integer or an exact numeric string')


def exact_keys(value, required, optional=()):
    if not isinstance(value, dict) or not set(required) <= value.keys() <= set(required) | set(optional):
        raise BadInput(f'expected {sorted(required)}, optional {sorted(optional)}')


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False)


def fingerprint(value):
    return hashlib.sha256(canonical(value).encode('ascii')).hexdigest()


@dataclass(frozen=True)
class Change:
    action: str
    subject: str
    payload: dict

    def as_record(self):
        return self.action, self.subject, canonical(self.payload)
