"""Small fixtures and an intentionally simple baseline with a narrow contract."""

from datetime import UTC, datetime, timedelta
from math import fsum

from hydropower.model import Case, Interval, Plant, Schedule, Step


def two_hours() -> Case:
    """Synthetic UTC timestamps. The prices are invented and known to both policies."""
    t = datetime(2025, 1, 1, tzinfo=UTC)
    hour = timedelta(hours=1)
    plant = Plant(
        capacity_m3=3600, initial_m3=3600, terminal_m3=0, max_flow_m3s=1, mwh_per_m3=0.00025
    )
    return Case(plant, (Interval(t, t + hour, 200), Interval(t + hour, t + 2 * hour, 800)))


def immediate(case: Case) -> Schedule:
    """Spend all water above the target as early as possible in a no-inflow fixture."""
    p = case.plant
    if (
        p.terminal_m3 is None
        or p.terminal_m3 > p.initial_m3
        or any(slot.inflow_m3s for slot in case.intervals)
    ):
        raise ValueError("immediate requires no inflow and a reachable fixed terminal stock")
    stock = p.initial_m3
    steps = []
    for slot in case.intervals:
        volume = min(stock - p.terminal_m3, p.max_flow_m3s * slot.seconds)
        if p.max_power_mw is not None:
            volume = min(volume, p.max_power_mw * slot.seconds / 3600 / p.mwh_per_m3)
        stock -= volume
        energy = volume * p.mwh_per_m3
        steps.append(
            Step(
                slot.start,
                slot.end,
                volume / slot.seconds,
                0,
                stock,
                energy * 3600 / slot.seconds,
                energy,
                energy * slot.price_per_mwh,
            )
        )
    if abs(stock - p.terminal_m3) > 1e-6:
        raise ValueError("immediate cannot reach the terminal target")
    return Schedule(tuple(steps), fsum(s.revenue for s in steps))
