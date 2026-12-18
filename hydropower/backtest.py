"""Single-day scheduling and the original February development study."""

from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta

from .experiment import Outcome, commit, score
from .model import Case, Interval, Plant
from .prices import DATES, DELIVERY, HOUR, OSLO, WEEK, grid, source_grid
from .verify import VerificationError

M3_PER_MWH = 3600
INFLOW_M3S = 4.0


@dataclass(frozen=True)
class Day:
    day: date
    cutoff: datetime
    forecast: Case
    actual: Case
    outcomes: tuple[Outcome, ...]
    source_starts: tuple[datetime, ...] = ()

    @property
    def weekly(self) -> Outcome:
        return next(run for run in self.outcomes if run.name == "Weekly")

    @property
    def gain_nok(self) -> float:
        return self.weekly.cash - self.outcomes[0].cash

    @property
    def opportunity_nok(self) -> float:
        return self.outcomes[-1].cash - self.outcomes[0].cash


def decision_time(day: date) -> datetime:
    return datetime.combine(day - timedelta(days=1), time(11, 45), OSLO)


def check_grid(day: date, periods: tuple[Interval, ...]) -> None:
    for slot, expected in zip(periods, source_grid(day), strict=True):
        if slot.start != expected or slot.end != expected + HOUR:
            raise ValueError(f"{day} price history does not match local calendar at {expected}")


def weekly_inputs(
    day: date, history: tuple[Interval, ...], fallback: tuple[Interval, ...] = ()
) -> tuple[Interval, ...]:
    """Match local hours. Only a genuine DST gap may use a D−14 observation."""
    check_grid(day - WEEK, history)
    by_hour = {p.start.astimezone(OSLO).hour: p for p in history}
    if len(by_hour) != len(history):
        raise ValueError("ambiguous source hours outside the study contract")
    if len(history) == 23:
        check_grid(day - 2 * WEEK, fallback)
        for p in fallback:
            by_hour.setdefault(p.start.astimezone(OSLO).hour, p)
    periods = tuple(by_hour[t.astimezone(OSLO).hour] for t in grid(day))
    if max(p.end for p in periods) > decision_time(day):
        raise ValueError("weekly observations were unavailable at commitment")
    return periods


def forecast_case(day: date, inputs: tuple[Interval, ...], plant: Plant) -> Case:
    return Case(
        plant,
        tuple(
            Interval(start, start + HOUR, old.price_per_mwh, INFLOW_M3S)
            for start, old in zip(grid(day), inputs, strict=True)
        ),
    )


def weekly_forecast(day: date, history: tuple[Interval, ...], plant: Plant) -> Case:
    return forecast_case(day, weekly_inputs(day, history), plant)


def teaching_plant(capacity_mwh: float) -> Plant:
    capacity = capacity_mwh * M3_PER_MWH
    return Plant(
        capacity_m3=capacity,
        initial_m3=capacity / 2,
        terminal_m3=capacity / 2,
        max_flow_m3s=10,
        max_power_mw=10,
        mwh_per_m3=1 / M3_PER_MWH,
    )


def check_budget(day: date, plant: Plant, outcomes: tuple[Outcome, ...]) -> None:
    """The verified endpoint is the next day's opening. Stop on any deficit."""
    for outcome in outcomes:
        totals = outcome.totals
        if (
            abs(totals.energy_mwh - 96) > 1e-7
            or abs(totals.final_storage_m3 - plant.initial_m3) > 1e-6
            or abs(totals.spill_m3) > 1e-6
        ):
            raise VerificationError(f"{day} {outcome.name} failed the daily water budget")


def backtest(prices: dict[date, tuple[Interval, ...]], capacity_mwh: float = 32) -> tuple[Day, ...]:
    if set(prices) != set(DATES):
        raise ValueError("backtest needs exactly 25 January through 28 February 2025")
    plant = teaching_plant(capacity_mwh)
    runs = []
    for day in DELIVERY:
        forecast = weekly_forecast(day, prices[day - WEEK], plant)
        plans = commit(forecast)

        # Only now read the settlement prices. No reset can rescue a bad closing stock.
        observed = prices[day]
        check_grid(day, observed)
        actual = Case(plant, tuple(replace(p, inflow_m3s=INFLOW_M3S) for p in observed))
        outcomes = score(forecast, plans, actual, name="Weekly")
        check_budget(day, plant, outcomes)
        starts = tuple(slot.start for slot in prices[day - WEEK])
        runs.append(Day(day, decision_time(day), forecast, actual, outcomes, starts))
    return tuple(runs)
