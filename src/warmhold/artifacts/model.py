"""Local model probe and portable in-progress snapshot."""
from dataclasses import dataclass
from fractions import Fraction

from ..vault.contracts import BadInput, StateConflict, exact_keys, fingerprint, integer, number, token
from .contracts import vector


@dataclass(frozen=True)
class Snapshot:
    build: str
    manifest: str
    source: str
    pages: int
    identity: str

    def as_dict(self):
        return dict(build=self.build, manifest=self.manifest, source=self.source, pages=self.pages,
                    snapshot=self.identity)


def pack(build, source, pages):
    source = token(source, 'source attempt')
    pages = integer(pages, 'cached pages', 0, build.total_pages)
    body = dict(build=build.name, manifest=build.digest, source=source, pages=pages)
    return Snapshot(build.name, build.digest, source, pages, fingerprint(body))


def unpack(build, raw):
    exact_keys(raw, ("source", "pages", "snapshot", "manifest", "build"))
    formed = pack(build, raw['source'], raw['pages'])
    if formed.as_dict() != raw:
        raise StateConflict('prewarm snapshot does not describe the selected build and page progress')
    return formed.pages


def evaluate(build, values):
    features = vector(values, 'features', len(build.weights))
    contributions = tuple(value * weight for value, weight in zip(features, build.weights))
    result = sum(contributions, build.intercept)
    return dict(value=str(result), dimensions=len(features), contribution=list(map(str, contributions)))


def baseline_probes(build):
    width = len(build.weights)
    neutral = evaluate(build, [0] * width)
    samples = []
    for index in range(width):
        axis = [0] * width
        axis[index] = 1
        output = evaluate(build, axis)
        samples.append(dict(index=index, value=output['value'], deviation=str(Fraction(output['value']) -
                                                                             Fraction(neutral['value']))))
    return dict(build=build.name, digest=build.digest, zero=neutral['value'], axes=samples)


def comparison(before, after):
    shape = len(before.weights) == len(after.weights)
    weight_delta = [str(b - a) for a, b in zip(before.weights, after.weights)] if shape else None
    return dict(compatible_input=shape, weight_delta=weight_delta, intercept_delta=str(after.intercept - before.intercept),
                memory_delta=after.memory - before.memory, pages_delta=after.total_pages - before.total_pages,
                same_tensor=shape and before.weights == after.weights and before.intercept == after.intercept)


def batch_probe(build, rows):
    if not isinstance(rows, list) or not 1 <= len(rows) <= 128:
        raise BadInput('probe requires between 1 and 128 input vectors')
    results = [evaluate(build, values) for values in rows]
    scalars = [Fraction(row['value']) for row in results]
    return dict(results=results, count=len(results), minimum=str(min(scalars)), maximum=str(max(scalars)),
                average=str(sum(scalars) / len(scalars)))


def probe_contract(build, cases):
    if not isinstance(cases, list) or not 1 <= len(cases) <= 128:
        raise BadInput('probe contract needs one to 128 test cases')
    checked = []
    for index, case in enumerate(cases):
        exact_keys(case, ('values', 'expected'))
        expected = number(case['expected'], 'expected')
        got = Fraction(evaluate(build, case['values'])['value'])
        checked.append(dict(index=index, expected=str(expected), observed=str(got),
                            deviation=str(got - expected), matched=got == expected))
    passed = sum(row['matched'] for row in checked)
    errors = [abs(Fraction(row['deviation'])) for row in checked]
    largest = max(errors)
    return dict(axes=len(build.weights), cases=checked, passed=passed, failed=len(checked) - passed,
                max_absolute_deviation=str(largest), maximum_error_cases=[i for i, error in enumerate(errors)
                                                                         if error == largest])
