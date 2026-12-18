"""Issue forecasts from a bounded past, commit dispatch, then reveal the delivery profile."""

from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from math import fsum
from pathlib import Path

from .backtest import teaching_plant
from .dispatch_audit import audit_dispatch
from .experiment import commit, flat
from .forecast import TICKS, Forecast, Profile, grid, issue
from .model import Case, Interval, Schedule
from .prices import HOUR, load_prices
from .protocol import ALL_DAYS, SOURCE, TEST_DAYS, check_protocol
from .smard import DATA_DIR, load_no2
from .verify import VerificationError, settle

NO5_HASH = "0eec6ea15a6fff12d1c1f253db1cc1a7410a053e338a1cc68a3c464653e9e392"
NO2_HASH = "021e5f97d1c854709d9252939951d193bd83acaff9e4f16e98e484b46d41fd46"
METHODS = ("flat", "daily", "weekly", "blend", "perfect")


@dataclass(frozen=True)
class Design:
    zone: str
    capacity: int
    per_hour: int

    @property
    def currency(self) -> str:
        return {"NO5": "NOK", "NO2": "EUR"}[self.zone]

    @property
    def key(self) -> str:
        return f"{self.zone}-{self.capacity}MWh-{60 // self.per_hour}min"


PRIMARY = Design("NO5", 32, 1)
NATIVE = Design("NO2", 32, 4)
RESTRICTED = Design("NO2", 32, 1)
STUDIES = (PRIMARY, Design("NO5", 16, 1), Design("NO5", 64, 1), RESTRICTED, NATIVE)


@dataclass(frozen=True)
class Decision:
    method: str
    case: Case
    schedule: Schedule


@dataclass(frozen=True)
class Result:
    method: str
    schedule: Schedule
    low: float
    high: float
    forecast: tuple[float, ...]

    @property
    def cash(self) -> float:
        return self.schedule.objective


@dataclass(frozen=True)
class Delivery:
    day: date
    design: Design
    weight: float
    actual: Case
    results: dict[str, Result]


def no5_profiles() -> tuple[Profile, ...]:
    check_protocol()
    return load_hourly(SOURCE, ALL_DAYS, NO5_HASH)


def load_hourly(folder: Path, dates: tuple[date, ...], fingerprint: str) -> tuple[Profile, ...]:
    if sha256((folder / "manifest.json").read_bytes()).hexdigest() != fingerprint:
        raise VerificationError(f"snapshot manifest changed in {folder.name}")
    hourly = load_prices(folder, dates=dates)
    west = []
    for day, slots in hourly.items():
        ticks = tuple(round(p.price_per_mwh * TICKS) for p in slots)
        if any(t / TICKS != p.price_per_mwh for t, p in zip(ticks, slots, strict=True)):
            raise VerificationError(f"{day} NO5 price exceeds tick precision")
        west.append(Profile(day, 1, ticks))
    return tuple(west)


def panels() -> dict[str, tuple[Profile, ...]]:
    west = no5_profiles()
    if sha256((DATA_DIR / "manifest.json").read_bytes()).hexdigest() != NO2_HASH:
        raise VerificationError(f"snapshot manifest changed in {DATA_DIR.name}")
    south = tuple(Profile(d, 4, p) for d, p in load_no2().items())
    return {"NO5": west, "NO2": south}


def market(profile: Profile, design: Design) -> Case:
    """Hourly restrictions average four native prices without rounding at the hour."""
    if profile.frequency != {"NO5": 1, "NO2": 4}[design.zone]:
        raise ValueError("source resolution and zone differ")
    n = profile.frequency // design.per_hour
    if n not in (1, 4):
        raise ValueError("cannot manufacture finer prices")
    starts = grid(profile.day, design.per_hour)
    prices = profile.ticks
    return Case(
        teaching_plant(design.capacity),
        tuple(
            Interval(t, t + HOUR / design.per_hour, sum(prices[i * n : i * n + n]) / (n * TICKS), 4)
            for i, t in enumerate(starts)
        ),
        design.currency,
    )


def plan(design: Design, forecast: Forecast) -> tuple[Decision, ...]:
    decisions = []
    for name in ("daily", "weekly", "blend"):
        case = market(getattr(forecast, name), design)
        if name == "daily":
            decisions.append(Decision("flat", case, flat(case)))
        decisions.append(Decision(name, case, commit(case)[1]))
    return tuple(decisions)


def _replay_quarters(schedule: Schedule, truth: Profile, capacity: int) -> None:
    """Expand every locked hourly MW to four physical quarters and recalculate stock and cash."""
    stock = capacity / 2
    cash = []
    for i, price in enumerate(truth.ticks):
        row = schedule.steps[i // 4]
        energy = row.power_mw / 4
        stock += 1 - energy
        cash.append(energy * price / TICKS)
        if not -1e-7 <= stock <= capacity + 1e-7:
            raise VerificationError("intra-hour storage violation")
        if i % 4 == 3 and abs(stock * 3600 - row.end_storage_m3) > 1e-6:
            raise VerificationError("hourly and quarter-hourly stocks differ")
    if abs(fsum(cash) - schedule.objective) > 1e-6:
        raise VerificationError("hourly and quarter-hourly settlement differ")


def evaluate(
    design: Design, decisions: tuple[Decision, ...], truth: Profile, weight: float
) -> Delivery:
    actual = market(truth, design)
    perfect = Decision("perfect", actual, commit(actual)[1])
    outcomes = {}
    for decision in (*decisions, perfect):
        schedule = settle(decision.case, decision.schedule, actual)
        if decision.method == "flat":
            low = high = schedule.objective
        else:
            bounds = audit_dispatch(decision.case, actual, schedule, ticks_per_unit=4 * TICKS)
            low, high = bounds.low, bounds.high
        if truth.frequency > design.per_hour:
            _replay_quarters(schedule, truth, design.capacity)
        if (
            abs(fsum(s.energy_mwh for s in schedule.steps) - 4 * len(truth.ticks) / truth.frequency)
            > 1e-7
        ):
            raise VerificationError("daily water budget changed")
        if (
            schedule.objective > perfect.schedule.objective + 1e-6
            or high > perfect.schedule.objective + 1e-6
        ):
            raise VerificationError("hindsight bound exceeded")
        prices = (
            ()
            if decision.method in ("flat", "perfect")
            else tuple(p.price_per_mwh for p in decision.case.intervals)
        )
        outcomes[decision.method] = Result(decision.method, schedule, low, high, prices)
    if tuple(outcomes) != METHODS:
        raise VerificationError("incomplete comparison")
    return Delivery(truth.day, design, weight, actual, outcomes)


def run() -> dict[Design, list[Delivery]]:
    data = panels()
    results = {design: [] for design in STUDIES}
    for i, day in enumerate(TEST_DAYS, 31):
        for zone, series in data.items():
            forecast = issue(day, series[max(0, i - 35) : i])
            designs = [d for d in STUDIES if d.zone == zone]
            plans = {d: plan(d, forecast) for d in designs}
            truth = series[i]
            for d in designs:
                results[d].append(evaluate(d, plans[d], truth, float(forecast.weight)))
        for smaller, bigger in ((STUDIES[1], PRIMARY), (PRIMARY, STUDIES[2]), (RESTRICTED, NATIVE)):
            a, b = (results[k][-1].results for k in (smaller, bigger))
            if (
                abs(a["flat"].cash - b["flat"].cash) > 1e-6
                or a["perfect"].cash > b["perfect"].cash + 1e-6
            ):
                raise VerificationError(f"{day} violated nested feasible sets or shared baseline")
    return results
