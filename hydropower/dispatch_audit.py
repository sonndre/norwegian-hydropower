"""Post-settlement optimality certificate for the single-reservoir teaching plant.

The two reported cash extremes use realized prices for tie diagnostics only.
This module cannot produce a schedule and imports no LP or forecasting code.
"""

from dataclasses import dataclass
from fractions import Fraction
from math import isfinite, ulp

from .model import Case, Plant, Schedule
from .verify import VerificationError, verify


@dataclass(frozen=True)
class DispatchAudit:
    """Amounts use the same currency as the inputs, following the model's field names."""

    optimum: float
    low: float
    high: float


def _ticks(price: float, scale: int) -> int:
    scaled = price * scale
    if not isfinite(scaled):
        raise VerificationError("price exceeds tick representation")
    units = round(scaled)
    # Accept binary representation noise, never silently round a model forecast.
    if abs(price - units / scale) > 4 * ulp(price):
        raise VerificationError(f"price {price} is off the declared 1/{scale} tick grid")
    return units


def _extreme(
    rows: list[tuple[int, int, int]], sign: int, capacity: int, opening: int, target: int
) -> tuple[int, int]:
    """Maximize (planning value, signed cash) in ticks times quarter-MWh."""
    # In 0.25 MWh units this is a flow network with integral supplies and
    # bounds. An optimum and both extrema on its optimal face occur at
    # integral vertices. Each unit sold occupies one turbine slot.
    water = opening
    pending = []
    value = cash = 0
    for i, (quarters, price, actual) in enumerate(rows):
        water += 4 * quarters
        pending.extend([(price, sign * actual)] * (10 * quarters))
        pending.sort()
        # Invariant: for each feasible additional release count, the best
        # prefix takes that many highest pending slots. Appending this
        # interval merges the two sorted lists of marginal release values.
        # No feasible prefix can sell more units than it has received.
        del pending[:-water]
        # The upper storage bound forces some sales in every continuation.
        # Commit just those top slots. At the last step the fixed endpoint
        # specifies the exact number required, even at negative prices.
        limit = target if i == len(rows) - 1 else capacity
        while water > limit:
            planned, signed = pending.pop()
            value += planned
            cash += sign * signed
            water -= 1
    return value, cash


def audit_dispatch(
    forecast: Case, actual: Case, settled: Schedule, *, ticks_per_unit: int = 100
) -> DispatchAudit:
    """Verify a settled plan against the exact optimum and tied cash range.

    Pass the same case twice to check a plan before settlement or to certify
    hindsight. The default grid is hundredths per MWh. Use 10_000 for four
    decimals and 40_000 for exact means of four such prices. Opening and
    terminal stocks must both be fixed multiples of 0.25 MWh. All periods
    must last 15 or 60 minutes. The physical replay uses the usual model
    tolerances. Optimality compares the reported flows as exact decimals.
    """
    if type(ticks_per_unit) is not int or ticks_per_unit <= 0:
        raise ValueError("ticks_per_unit must be a positive integer")
    volume = forecast.plant.capacity_m3
    initial = forecast.plant.initial_m3
    terminal = forecast.plant.terminal_m3
    if terminal is None:
        raise VerificationError("audit requires a fixed terminal stock")
    expected = Plant(volume, initial, terminal, 10, 1 / 3600, max_power_mw=10)
    if volume / 3600 not in (16, 32, 64) or forecast.plant != expected or actual.plant != expected:
        raise VerificationError("audit requires matching 16, 32 or 64 MWh plants and endpoints")
    if initial % 900 or terminal % 900:
        raise VerificationError("opening and terminal stocks must be multiples of 0.25 MWh")
    capacity, opening, target = int(volume / 900), int(initial / 900), int(terminal / 900)
    if forecast.currency != actual.currency:
        raise VerificationError("audit cannot change currency")
    if len(forecast.intervals) != len(actual.intervals):
        raise VerificationError("forecast and actual grids differ")
    rows = []
    for f, a in zip(forecast.intervals, actual.intervals, strict=True):
        if (f.start, f.end) != (a.start, a.end) or f.seconds not in (900, 3600):
            raise VerificationError("audit requires matching 15- or 60-minute intervals")
        if f.inflow_m3s != 4 or a.inflow_m3s != 4:
            raise VerificationError("audit requires steady 4 MW-equivalent inflow")
        quarters = int(f.seconds / 900)
        price = _ticks(f.price_per_mwh, ticks_per_unit)
        realized = _ticks(a.price_per_mwh, ticks_per_unit)
        rows.append((quarters, price, realized))
    # Constant inflow makes this necessary and sufficient. A constant release
    # at the required average moves stock linearly between the two endpoints.
    duration = sum(q for q, _, _ in rows)
    required = opening + 4 * duration - target
    if not 0 <= required <= 10 * duration:
        raise VerificationError("terminal stock is unreachable from this opening")

    verify(actual, settled)
    chosen_value = chosen_cash = 0
    for (quarters, price, realized), step in zip(rows, settled.steps, strict=True):
        # At the fixed yield 1 m³/s gives 1 MW. A feasible tie may use
        # fractional flows, so never round the candidate to a vertex.
        release = Fraction(str(step.flow_m3s)) * quarters
        chosen_value += price * release
        chosen_cash += realized * release

    best, low = _extreme(rows, -1, capacity, opening, target)
    upper_best, high = _extreme(rows, 1, capacity, opening, target)
    if chosen_value != best or upper_best != best:
        raise VerificationError("settled dispatch is not optimal at the planning prices")
    if not low <= chosen_cash <= high:
        raise VerificationError("settled cash outside the range of optimal dispatches")
    scale = 4 * ticks_per_unit
    return DispatchAudit(best / scale, low / scale, high / scale)
