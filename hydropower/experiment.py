"""Lock in dispatch before evaluating it at realized prices."""

from dataclasses import dataclass
from math import fsum

from .model import Case, Result, Schedule, Status, Step
from .solver import solve
from .verify import Totals, VerificationError, settle, verify


@dataclass(frozen=True)
class Outcome:
    """A schedule and verified totals, both marked at realized prices."""

    name: str
    schedule: Schedule
    totals: Totals

    @property
    def cash(self) -> float:
        return self.totals.revenue


def flat(case: Case) -> Schedule:
    """Pass constant inflow through the turbine, keeping the opening stock intact."""
    plant = case.plant
    rate = case.intervals[0].inflow_m3s
    if plant.terminal_m3 != plant.initial_m3 or any(s.inflow_m3s != rate for s in case.intervals):
        raise ValueError("flat requires steady inflow and equal opening and closing storage")
    power = rate * 3600 * plant.mwh_per_m3
    rows = []
    for slot in case.intervals:
        energy = power * slot.seconds / 3600
        rows.append(
            Step(
                slot.start,
                slot.end,
                rate,
                0,
                plant.initial_m3,
                power,
                energy,
                energy * slot.price_per_mwh,
            )
        )
    schedule = Schedule(tuple(rows), fsum(row.revenue for row in rows))
    verify(case, schedule)
    return schedule


def compare(case: Case, baseline: Schedule, result: Result) -> tuple[Totals, Totals]:
    """Check a claimed optimum against a feasible alternative on one price vector."""
    if result.status != Status.OPTIMAL or result.schedule is None:
        raise VerificationError(f"cannot report {result.status}: {result.message}")
    reference = verify(case, baseline)
    best = verify(case, result.schedule)
    if abs(reference.final_storage_m3 - best.final_storage_m3) > 1e-6:
        raise VerificationError("unequal final inventory would confound the timing comparison")
    if abs(reference.spill_m3 - best.spill_m3) > 1e-6:
        raise VerificationError("unequal spill would change the amount of water turbined")
    if best.revenue < reference.revenue - 1e-6:
        raise VerificationError("claimed optimum earns less than a feasible baseline")
    return reference, best


def commit(forecast: Case) -> tuple[Schedule, Schedule]:
    """Freeze the two feasible decisions without access to the settlement case."""
    baseline = flat(forecast)
    decision = solve(forecast)
    compare(forecast, baseline, decision)
    assert decision.schedule is not None
    return baseline, decision.schedule


def score(
    forecast: Case, plans: tuple[Schedule, Schedule], realized: Case, name: str = "Forecast"
) -> tuple[Outcome, Outcome, Outcome]:
    """Settle immutable dispatch and compute a separate full-information bound."""
    baseline = settle(forecast, plans[0], realized)
    frozen = settle(forecast, plans[1], realized)
    hindsight = solve(realized)
    base_totals, upper = compare(realized, baseline, hindsight)
    chosen, _ = compare(realized, frozen, hindsight)
    assert hindsight.schedule is not None
    return (
        Outcome("Flat", baseline, base_totals),
        Outcome(name, frozen, chosen),
        Outcome("Hindsight", hindsight.schedule, upper),
    )


def evaluate(forecast: Case, realized: Case) -> tuple[Outcome, Outcome, Outcome]:
    """Compare flat, forecast and hindsight under a common physical budget."""
    return score(forecast, commit(forecast), realized)
