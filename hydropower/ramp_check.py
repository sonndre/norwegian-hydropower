"""Replay a continuous linear power path without the solver or its constraint matrix."""

from dataclasses import dataclass
from itertools import pairwise
from math import fsum, isfinite

from .model import Case, Schedule, _finite
from .verify import VerificationError, verify

STOCK_TOL_MWH = 1e-8
POWER_TOL_MW = 1e-8


@dataclass(frozen=True)
class RampPlan:
    boundary_mw: tuple[float, ...]  # n+1 instantaneous values
    schedule: Schedule  # n time averages, used for settlement
    rounds: int  # additional solves after checking the first relaxation


@dataclass(frozen=True)
class StockRange:
    low: float
    high: float


def rating(case: Case, previous_mw: float, final_mw: float, mw_per_hour: float) -> float:
    plant = case.plant
    if plant.max_spill_m3s or plant.terminal_m3 is None:
        raise ValueError("ramping requires zero bypass capacity and a fixed terminal volume")
    maximum = plant.max_flow_m3s * 3600 * plant.mwh_per_m3
    if plant.max_power_mw is not None:
        maximum = min(maximum, plant.max_power_mw)
    _finite("mw_per_hour", mw_per_hour)
    _finite("previous_mw", previous_mw)
    _finite("final_mw", final_mw)
    if max(previous_mw, final_mw) > maximum:
        raise ValueError("boundary power exceeds the turbine or generator rating")
    return maximum


def verify_plan(
    case: Case, previous_mw: float, final_mw: float, mw_per_hour: float, plan: RampPlan
) -> tuple[StockRange, ...]:
    """Verify delivery and return the continuous stock range in MWh for every interval."""
    maximum = rating(case, previous_mw, final_mw, mw_per_hour)
    verify(case, plan.schedule)
    power = plan.boundary_mw
    if len(power) != len(case.intervals) + 1 or any(
        not isfinite(p) or not -POWER_TOL_MW <= p <= maximum + POWER_TOL_MW for p in power
    ):
        raise VerificationError("invalid instantaneous power path")
    if max(abs(power[0] - previous_mw), abs(power[-1] - final_mw)) > POWER_TOL_MW:
        raise VerificationError("incorrect opening or closing MW")

    k = case.plant.mwh_per_m3
    stock = case.plant.initial_m3 * k
    capacity = case.plant.capacity_m3 * k
    ranges = []
    for i, (slot, step, (a, b)) in enumerate(
        zip(case.intervals, plan.schedule.steps, pairwise(power), strict=True), 1
    ):
        h = slot.seconds / 3600
        if abs(b - a) > mw_per_hour * h + POWER_TOL_MW:
            raise VerificationError(f"interval {i}: ramp limit exceeded")
        # Integrate in elapsed hours. A root of the net inflow is the only possible
        # interior extremum. It need not coincide with the midpoint.
        slope = (b - a) / h
        incoming = slot.inflow_m3s * 3600 * k
        generation = a * h + slope * h**2 / 2
        end = fsum((stock, incoming * h, -generation))
        if (
            step.spill_m3s != 0
            or abs(generation / h - step.power_mw) > POWER_TOL_MW
            or abs(generation - step.energy_mwh) > STOCK_TOL_MWH
            or abs(end - step.end_storage_m3 * k) > STOCK_TOL_MWH
        ):
            raise VerificationError(f"interval {i}: power path disagrees with the schedule")
        levels = [stock, end]
        if slope:
            t = (incoming - a) / slope
            if 0 < t < h:
                levels.append(stock + (incoming - a) * t - slope * t**2 / 2)
        if min(levels) < -STOCK_TOL_MWH or max(levels) > capacity + STOCK_TOL_MWH:
            raise VerificationError(f"interval {i}: continuous storage outside [0, {capacity}] MWh")
        ranges.append(StockRange(min(levels), max(levels)))
        stock = end
    return tuple(ranges)
