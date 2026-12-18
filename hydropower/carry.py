"""Receding-horizon operation. Only the first local day of each plan is binding."""

from dataclasses import dataclass, replace
from datetime import date
from fractions import Fraction
from math import fsum

from .backtest import M3_PER_MWH, teaching_plant
from .dispatch_audit import audit_dispatch
from .forecast import DAY, TICKS, Profile, blend, issue, lag
from .model import Case, Schedule, Status, Step
from .solver import solve
from .verify import VerificationError, settle, verify
from .walk_forward import PRIMARY, market

PLANT = teaching_plant(PRIMARY.capacity)
POLICIES = ("reset", "rolling", "fixed", "daily_perfect", "annual_perfect")
SELECTED_TARGET = 4


@dataclass(frozen=True)
class Window:
    day: date
    weight: Fraction
    prices: Case
    reset: Schedule
    plan: Schedule

    @property
    def hours(self) -> int:
        return len(self.reset.steps)

    @property
    def closing_m3(self) -> float:
        return self.plan.steps[self.hours - 1].end_storage_m3


@dataclass(frozen=True)
class Study:
    windows: tuple[Window, ...]
    actual: Case
    reset: Schedule
    rolling: Schedule
    fixed: Schedule
    fixed_range: tuple[float, float]
    daily_perfect: Schedule
    annual_perfect: Schedule


def optimum(case: Case) -> Schedule:
    """Check the full planned objective without requiring any settlement prices."""
    result = solve(case)
    if result.status != Status.OPTIMAL or result.schedule is None:
        raise VerificationError(f"uncertified {case.intervals[0].start}: {result.message}")
    # This certificate uses only the prices supplied to the LP.
    audit_dispatch(case, case, result.schedule, ticks_per_unit=TICKS)
    return result.schedule


def commit_window(
    day: date, past: tuple[Profile, ...], opening_m3: float, *, final: bool
) -> Window:
    """The 11:45 D−1 decision has no input for subsequent realized prices."""
    forecast = issue(day, past)
    today = market(forecast.blend, PRIMARY)
    intervals = today.intervals
    if not final:
        history = {p.day: p for p in past}
        target = day + DAY
        # Relative to D+1 these are lags 2 and 7, i.e. D-1 and D-6.
        tail = blend(lag(target, history, 2), lag(target, history, 7), forecast.weight)
        intervals += market(tail, PRIMARY).intervals
    prices = Case(replace(PLANT, initial_m3=opening_m3), intervals)
    return Window(day, forecast.weight, prices, optimum(today), optimum(prices))


def _join(rows: tuple[Step, ...]) -> Schedule:
    return Schedule(rows, fsum(r.revenue for r in rows))


def fixed_decisions(
    windows: tuple[Window, ...], target_mwh: int
) -> tuple[tuple[Case, Schedule], ...]:
    """Set every internal midnight to the same target using forecast data only."""
    if type(target_mwh) is not int or not 0 <= target_mwh <= PRIMARY.capacity:
        raise ValueError("fixed target must be a whole number of MWh within storage limits")
    stock = PLANT.initial_m3
    plans = []
    for i, w in enumerate(windows):
        end = PLANT.terminal_m3 if i == len(windows) - 1 else target_mwh * M3_PER_MWH
        plant = replace(PLANT, initial_m3=stock, terminal_m3=end)
        case = Case(plant, w.prices.intervals[: w.hours])
        schedule = w.reset if plant == PLANT else optimum(case)
        plans.append((case, schedule))
        stock = schedule.steps[-1].end_storage_m3
    return tuple(plans)


def fixed_path(
    windows: tuple[Window, ...], actual: Case, target_mwh: int
) -> tuple[Schedule, tuple[float, float]]:
    """Only reprice the fixed plans once every decision is locked."""
    steps, lows, highs = [], [], []
    for case, schedule in fixed_decisions(windows, target_mwh):
        truth = Case(
            case.plant,
            actual.intervals[len(steps) : len(steps) + len(case.intervals)],
            actual.currency,
        )
        realized = settle(case, schedule, truth)
        bounds = audit_dispatch(case, truth, realized, ticks_per_unit=TICKS)
        steps.extend(realized.steps)
        lows.append(bounds.low)
        highs.append(bounds.high)
    result = _join(tuple(steps))
    verify(actual, result)
    return result, (fsum(lows), fsum(highs))


def score(windows: tuple[Window, ...], delivery: tuple[Profile, ...]) -> Study:
    """Settle the implemented path once. The water replay has no midnight resets."""
    if not windows or len(windows) != len(delivery):
        raise ValueError("need one committed window per delivery date")
    actual_days = tuple(market(p, PRIMARY) for p in delivery)
    actual = Case(PLANT, tuple(i for d in actual_days for i in d.intervals))
    for i, (window, obs) in enumerate(zip(windows, delivery, strict=True)):
        expected = len(obs.ticks)
        if i + 1 < len(windows):
            expected += len(delivery[i + 1].ticks)
        if (
            window.day != obs.day
            or window.hours != len(obs.ticks)
            or len(window.plan.steps) != expected
        ):
            raise VerificationError(f"{obs.day} incomplete or shifted horizon")
        opening = windows[i - 1].closing_m3 if i else PLANT.initial_m3
        if window.prices.plant != replace(PLANT, initial_m3=opening):
            raise VerificationError(f"{obs.day} midnight opening differs from committed stock")
        verify(window.prices, window.plan)
        verify(Case(PLANT, window.prices.intervals[: window.hours]), window.reset)

    forecast = Case(PLANT, tuple(i for w in windows for i in w.prices.intervals[: w.hours]))
    reset = _join(tuple(s for w in windows for s in w.reset.steps))
    first_days = _join(tuple(s for w in windows for s in w.plan.steps[: w.hours]))
    baseline = settle(forecast, reset, actual)
    rolling = settle(forecast, first_days, actual)
    daily = _join(tuple(s for day in actual_days for s in optimum(day).steps))
    full = optimum(actual)
    fixed, bounds = fixed_path(windows, actual, SELECTED_TARGET)
    paths = Study(windows, actual, baseline, rolling, fixed, bounds, daily, full)
    for name in POLICIES:
        schedule = getattr(paths, name)
        totals = verify(actual, schedule)
        if abs(totals.energy_mwh - 4 * len(actual.intervals)) > 1e-7:
            raise VerificationError(f"{name} changed the full-period water budget")
        if totals.revenue > full.objective + 1e-6:
            raise VerificationError(f"{name} exceeds full-period hindsight")
    if daily.objective + 1e-6 < baseline.objective:
        raise VerificationError("daily hindsight below feasible daily reset")
    return paths


def simulate(series: tuple[Profile, ...]) -> Study:
    """Use the first month for initialization, then operate in calendar order."""
    if len(series) <= 31:
        raise ValueError("need 31 warm-up days and at least one delivery day")
    windows = []
    stock = PLANT.initial_m3
    start = series[0].day
    for i in range(31, len(series)):
        day = start + i * DAY
        w = commit_window(day, series[max(0, i - 35) : i], stock, final=i == len(series) - 1)
        windows.append(w)
        stock = w.closing_m3
    return score(tuple(windows), series[31:])
