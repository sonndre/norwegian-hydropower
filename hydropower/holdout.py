"""Frozen four-policy NO5 evaluation, independent of the February development results."""

import json
from dataclasses import replace
from datetime import date
from hashlib import sha256
from math import fsum
from pathlib import Path

from .backtest import (
    INFLOW_M3S,
    Day,
    check_budget,
    check_grid,
    decision_time,
    forecast_case,
    teaching_plant,
    weekly_inputs,
)
from .experiment import Outcome, commit, score
from .model import Case, Interval, Schedule, Step
from .prices import HOLDOUT_DATES, HOLDOUT_DAYS, WEEK
from .verify import VerificationError, settle, verify

PROTOCOL = Path(__file__).resolve().parents[1] / "studies" / "no5-2025-04-09.json"
PROTOCOL_SHA256 = "757faae1483c908f02bdefab44daced2f63a7bc9ef1c37e8850692ce0c6260fa"


def read_protocol(path: Path = PROTOCOL) -> dict:
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != PROTOCOL_SHA256:
        raise VerificationError("frozen NO5 strategy file changed")
    return json.loads(raw)


def january_plan(case: Case, powers: tuple[int, ...]) -> Schedule:
    """Execute the 24 frozen powers in Oslo order, with no new optimization."""
    p = case.plant
    stock = p.initial_m3
    steps = []
    for slot, power in zip(case.intervals, powers, strict=True):
        energy = power * slot.seconds / 3600
        release = energy / p.mwh_per_m3
        stock += slot.inflow_m3s * slot.seconds - release
        steps.append(
            Step(
                slot.start,
                slot.end,
                release / slot.seconds,
                0,
                stock,
                power,
                energy,
                energy * slot.price_per_mwh,
            )
        )
    plan = Schedule(tuple(steps), fsum(s.revenue for s in steps))
    verify(case, plan)
    return plan


def holdout(prices: dict[date, tuple[Interval, ...]]) -> tuple[Day, ...]:
    rules = read_protocol()
    if set(prices) != set(HOLDOUT_DATES):
        raise ValueError("expected 183 deliveries and eight March history dates")
    plant = teaching_plant(rules["plant"]["usable_mwh"])
    powers = tuple(rules["january_mw_by_local_start_hour"])
    days = []
    for day in HOLDOUT_DAYS:
        history = prices[day - WEEK]
        fallback = prices[day - 2 * WEEK] if day == date(2025, 4, 6) else ()
        inputs = weekly_inputs(day, history, fallback)
        forecast = forecast_case(day, inputs, plant)
        fixed = january_plan(forecast, powers)
        plans = commit(forecast)

        # No access to the delivery day's prices until all three decisions are fixed.
        observed = prices[day]
        check_grid(day, observed)
        actual = Case(plant, tuple(replace(p, inflow_m3s=INFLOW_M3S) for p in observed))
        settled = settle(forecast, fixed, actual)
        january = Outcome("January", settled, verify(actual, settled))
        flat, weekly, hindsight = score(forecast, plans, actual, name="Weekly")
        if january.cash > hindsight.cash + 1e-6:
            raise VerificationError(f"{day} January schedule exceeded the hindsight bound")
        outcomes = (flat, january, weekly, hindsight)
        check_budget(day, plant, outcomes)
        days.append(
            Day(day, decision_time(day), forecast, actual, outcomes, tuple(p.start for p in inputs))
        )
    return tuple(days)
