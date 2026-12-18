"""Exact one-dimensional continuation curves for the hourly teaching plant."""

from dataclasses import dataclass, replace
from datetime import date
from fractions import Fraction
from functools import lru_cache

from hydropower.backtest import M3_PER_MWH
from hydropower.carry import PLANT, SELECTED_TARGET, optimum
from hydropower.forecast import DAY, Profile, blend, issue, lag
from hydropower.model import Case, Schedule
from hydropower.walk_forward import PRIMARY, market

N = 14
SCALE = N * N
STOCKS = range(33)
END = 16
HISTORY = 35 + N
POLICIES = ("fixed", "mean", "scenario")


@dataclass(frozen=True)
class Outlook:
    today: Profile
    weight: Fraction
    tomorrow: Profile | None
    quotes: tuple[tuple[int, ...], ...]  # Tomorrow's prices in 1/14 ticks.


@lru_cache(maxsize=32)
def pair(day, past):
    """Both forecasts are issued at the same time, on day minus one."""
    forecast = issue(day, past)
    history = {p.day: p for p in past}
    target = day + DAY
    tail = blend(lag(target, history, 2), lag(target, history, 7), forecast.weight)
    return forecast.blend, forecast.weight, tail


def outlook(day: date, past: tuple[Profile, ...], *, final: bool) -> Outlook:
    if len(past) != HISTORY or any(
        p.day != day - (HISTORY - i) * DAY or p.frequency != 1 for i, p in enumerate(past)
    ):
        raise ValueError("expected 49 hourly profiles strictly before delivery")
    if final:
        f = issue(day, past[-35:])
        return Outlook(f.blend, f.weight, None, ())
    current, weight, tail = pair(day, past[-35:])
    revisions = []
    prior = pair(day - N * DAY, past[:35])[2]
    for i in range(1, N + 1):
        revised, _, following = pair(day - (N - i) * DAY, past[i : i + 35])
        if revised.day != prior.day or len(prior.ticks) != 24:
            raise ValueError("the revision panel requires aligned ordinary days")
        revisions.append(tuple(x - y for x, y in zip(revised.ticks, prior.ticks, strict=True)))
        prior = following
    sums = tuple(map(sum, zip(*revisions, strict=True)))
    quotes = tuple(
        tuple(N * (p + e) - s for p, e, s in zip(tail.ticks, vector, sums, strict=True))
        for vector in revisions
    )
    if any(sum(column) != SCALE * p for column, p in zip(zip(*quotes), tail.ticks, strict=True)):
        raise ArithmeticError("scenarios changed the mean forecast")
    return Outlook(current, weight, tail, quotes)


def values(prices, boundary, *, backward):
    """All closing-stock values, or all opening-stock values in reverse time.

    In forward time a sale g maps stock s to s + 4 - g. In reverse it
    maps the known closing stock back to s - 4 + g. Missing states are
    unreachable, which matters with negative prices and a fixed endpoint.
    """
    if len(prices) != 24 or any(type(p) is not int for p in prices):
        raise ValueError("expected 24 integer prices")
    if type(boundary) is not int or boundary not in STOCKS:
        raise ValueError("invalid reservoir boundary")
    best = {boundary: 0}
    for price in reversed(prices) if backward else prices:
        updated = {}
        for stock, cash in best.items():
            for generation in range(11):
                other = stock + (generation - 4 if backward else 4 - generation)
                if other not in STOCKS:
                    continue
                value = cash + generation * price
                if other not in updated or value > updated[other]:
                    updated[other] = value
        best = updated
    curve = tuple(best[s] for s in STOCKS)
    if any(2 * curve[j] < curve[j - 1] + curve[j + 1] for j in range(1, 32)):
        raise ArithmeticError("nonconcave water value")
    return curve


@dataclass(frozen=True)
class Continuation:
    mean: tuple[int, ...]
    expected: tuple[int, ...]  # average branch optimum in 1/196 ticks


def continuation(f: Outlook) -> Continuation:
    if f.tomorrow is None or len(f.quotes) != N:
        raise ValueError("missing forecast branches")
    mean = values(f.tomorrow.ticks, END, backward=True)
    branches = (values(q, END, backward=True) for q in f.quotes)
    expected = tuple(map(sum, zip(*branches, strict=True)))
    if any(expected[b] < SCALE * mean[b] for b in STOCKS):
        raise ArithmeticError("adaptive dispatch below the feasible common dispatch")
    return Continuation(mean, expected)


def targets(today, curves, policy):
    """Return all optimal stocks in ascending order. No settlement inputs."""
    if curves is None:
        return (END,)
    if policy == "fixed":
        return (SELECTED_TARGET,)
    if policy == "mean":
        objective = [today[b] + curves.mean[b] for b in STOCKS]
    elif policy == "scenario":
        objective = [SCALE * today[b] + curves.expected[b] for b in STOCKS]
    else:
        raise ValueError("unknown water policy")
    best = max(objective)
    return tuple(b for b in STOCKS if objective[b] == best)


@dataclass(frozen=True)
class Plan:
    opening: int
    optima: tuple[int, ...]
    curve: tuple[int, ...]
    case: Case
    schedule: Schedule
    mw: tuple[int, ...]

    @property
    def closing(self):
        return self.optima[0]


def decide(f, curves, opening, policy):
    """Optimize the day at the smallest optimal target with the existing LP."""
    if policy not in POLICIES or (curves is None) != (f.tomorrow is None):
        raise ValueError("inconsistent planning horizon or policy")
    curve = values(f.today.ticks, opening, backward=False)
    optima = targets(curve, curves, policy)
    plant = replace(PLANT, initial_m3=opening * M3_PER_MWH, terminal_m3=optima[0] * M3_PER_MWH)
    case = Case(plant, market(f.today, PRIMARY).intervals)
    schedule = optimum(case)
    mw = tuple(int(step.power_mw) for step in schedule.steps)
    if any(q != row.power_mw for q, row in zip(mw, schedule.steps, strict=True)):
        raise ArithmeticError("nonintegral generation")
    if sum(p * q for p, q in zip(f.today.ticks, mw, strict=True)) != curve[optima[0]]:
        raise ArithmeticError("continuous LP and water balance recursion disagree")
    return Plan(opening, optima, curve, case, schedule, mw)


def plan(day, past, stocks, *, final):
    f = outlook(day, past, final=final)
    curves = None if final else continuation(f)
    decisions = {p: decide(f, curves, stocks[p], p) for p in POLICIES}
    return f, curves, decisions
