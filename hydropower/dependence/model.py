"""Change only the pairing of the original water study's hourly quotes."""

from dataclasses import replace
from hashlib import sha256
from itertools import combinations

from hydropower.water.model import SCALE, N, continuation, decide
from hydropower.winter.diagnostics import check_update

HOURS = range(24)
PAIRS = tuple(combinations(HOURS, 2))


def shuffled(day, paths):
    if len(paths) != N or any(len(q) != 24 for q in paths):
        raise ValueError("expected 14 complete paths")
    columns = []
    for h in HOURS:
        keys = [
            (sha256(f"no3-dependence-v1|{day}|{h}|{j}".encode("ascii")).digest(), j)
            for j in range(N)
        ]
        columns.append(tuple(paths[j][h] for _, j in sorted(keys)))
    return tuple(zip(*columns, strict=True))


def alternative(f, opening):
    """Use the original controller, including its tie rule and last-day constraint."""
    if f.tomorrow is None:
        return (), None, decide(f, None, opening, "scenario")
    paths = shuffled(f.today.day, f.quotes)
    altered = replace(f, quotes=paths)
    curves = continuation(altered)
    return paths, curves, decide(altered, curves, opening, "scenario")


def variogram(paths, observed):
    """Order one. Sum squared spread errors in (1/196 of a tick)², using Python ints."""
    if (
        len(observed) != 24
        or any(type(v) is not int for v in observed)
        or len(paths) != N
        or any(len(q) != 24 or any(type(v) is not int for v in q) for q in paths)
    ):
        raise ValueError("expected integer prices on a 14 by 24 grid")
    return sum(
        (SCALE * abs(observed[h] - observed[k]) - sum(abs(q[h] - q[k]) for q in paths)) ** 2
        for h, k in PAIRS
    )


def scores(f, other, observed):
    """Compare the two distributions with the next issued forecast of the same day."""
    if observed.day != f.tomorrow.day or len(observed.ticks) != 24:
        raise ValueError("wrong forecast target")
    for x, y in zip(zip(*f.quotes, strict=True), zip(*other, strict=True), strict=True):
        if sorted(x) != sorted(y):
            raise ArithmeticError("an hourly distribution changed")
    raw, mixed = [
        check_update(f.tomorrow.ticks, observed.ticks, paths)["crps_x2744"]
        for paths in (f.quotes, other)
    ]
    if raw != mixed:
        raise ArithmeticError("equal hourly distributions must have equal CRPS")
    return {
        "crps_x2744": raw,
        "scenario_vs": variogram(f.quotes, observed.ticks),
        "shuffled_vs": variogram(other, observed.ticks),
    }
