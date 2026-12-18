"""Physical replay. This module neither imports the optimizer nor reads its matrices."""

from dataclasses import dataclass, replace
from math import fsum, isclose, isfinite

from .model import Case, Schedule


class VerificationError(ValueError):
    """The first violated invariant, with the offending interval and units."""


@dataclass(frozen=True)
class Totals:
    revenue: float
    energy_mwh: float
    final_storage_m3: float
    spill_m3: float
    released_m3: float


def _check(where: str, name: str, actual: float, expected: float, unit: str) -> None:
    # Volumes use an absolute tolerance so large reservoirs cannot hide lost water.
    rel = 1e-10 if unit in {"NOK", "EUR"} else 0.0
    atol = 1e-6 if unit in {"m³", "NOK", "EUR"} else 1e-7
    if not (
        isfinite(actual)
        and isfinite(expected)
        and isclose(actual, expected, rel_tol=rel, abs_tol=atol)
    ):
        raise VerificationError(
            f"{where}: {name} expected {expected:.12g}, got {actual:.12g} {unit}"
        )


def _bounded(where: str, name: str, value: float, limit: float, unit: str) -> None:
    _check(where, name, value, min(limit, max(0.0, value)), unit)


def verify(case: Case, schedule: Schedule) -> Totals:
    """Reconstruct every boundary from flows. Never carry a reported stock forward."""
    plant = case.plant
    if len(schedule.steps) != len(case.intervals):
        raise VerificationError(
            f"interval {min(len(schedule.steps), len(case.intervals)) + 1}: "
            f"expected {len(case.intervals)} steps, got {len(schedule.steps)}"
        )
    stock = plant.initial_m3
    releases, spills, energies, cash = [], [], [], []
    for i, (slot, row) in enumerate(zip(case.intervals, schedule.steps, strict=True), 1):
        where = f"interval {i} ({slot.start.isoformat()})"
        if (row.start, row.end) != (slot.start, slot.end):
            raise VerificationError(
                f"{where}: expected {slot.start} to {slot.end}, got {row.start} to {row.end}"
            )
        seconds = (slot.end - slot.start).total_seconds()
        release = row.flow_m3s * seconds
        spill = row.spill_m3s * seconds
        _bounded(where, "turbine volume", release, plant.max_flow_m3s * seconds, "m³")
        _bounded(where, "spill volume", spill, plant.max_spill_m3s * seconds, "m³")
        stock = fsum((stock, slot.inflow_m3s * seconds, -release, -spill))
        _bounded(where, "storage", stock, plant.capacity_m3, "m³")
        _check(where, "reported storage", row.end_storage_m3, stock, "m³")

        # Recompute power from the release rate, then integrate over elapsed hours.
        power = row.flow_m3s * 3600.0 * plant.mwh_per_m3
        energy = power * (seconds / 3600.0)
        revenue = energy * slot.price_per_mwh
        if plant.max_power_mw is not None:
            _bounded(where, "generator rating", power, plant.max_power_mw, "MW")
        _check(where, "power", row.power_mw, power, "MW")
        _check(where, "energy", row.energy_mwh, energy, "MWh")
        _check(where, "revenue", row.revenue, revenue, case.currency)
        releases.append(release)
        spills.append(spill)
        energies.append(energy)
        cash.append(revenue)

    if plant.terminal_m3 is not None:
        _check(where, "terminal storage", stock, plant.terminal_m3, "m³")
    # The telescoping balance is a second, horizon-wide check on total generation.
    available = fsum(
        (
            plant.initial_m3,
            -stock,
            -fsum(spills),
            *(s.inflow_m3s * s.seconds for s in case.intervals),
        )
    )
    _check("horizon", "generation", fsum(energies), available * plant.mwh_per_m3, "MWh")
    _check("horizon", "objective", schedule.objective, fsum(cash), case.currency)
    return Totals(fsum(cash), fsum(energies), stock, fsum(spills), fsum(releases))


def settle(planning: Case, schedule: Schedule, realized: Case) -> Schedule:
    """Return a repriced copy. Only the prices may differ between cases."""
    verify(planning, schedule)
    if planning.currency != realized.currency:
        raise VerificationError("settlement cannot change currency")
    if planning.plant != realized.plant or len(planning.intervals) != len(realized.intervals):
        raise VerificationError("settlement requires the same plant and time grid")
    rows = []
    for i, (before, after, row) in enumerate(
        zip(planning.intervals, realized.intervals, schedule.steps, strict=True), 1
    ):
        if (before.start, before.end, before.inflow_m3s) != (
            after.start,
            after.end,
            after.inflow_m3s,
        ):
            raise VerificationError(f"interval {i}: settlement changed time or water inputs")
        amount = row.flow_m3s * after.seconds * planning.plant.mwh_per_m3 * after.price_per_mwh
        rows.append(replace(row, revenue=amount))
    priced = Schedule(tuple(rows), fsum(row.revenue for row in rows))
    verify(realized, priced)
    return priced
