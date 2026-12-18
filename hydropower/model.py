"""Input contracts and solver-neutral results. Times are normalized to UTC."""

from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from math import isfinite
from numbers import Real


def _finite(name: str, value: float, *, signed: bool = False) -> None:
    if isinstance(value, bool) or not isinstance(value, Real) or not isfinite(value):
        raise ValueError(f"{name} must be a finite number")
    if not signed and value < 0:
        raise ValueError(f"{name} must be nonnegative")


@dataclass(frozen=True)
class Plant:
    capacity_m3: float
    initial_m3: float
    terminal_m3: float | None  # None leaves the ending volume free, with zero residual value.
    max_flow_m3s: float
    mwh_per_m3: float
    max_spill_m3s: float = 0.0  # Optional controlled bypass, never automatic overflow.
    max_power_mw: float | None = None

    def __post_init__(self) -> None:
        for name, value in vars(self).items():
            if value is None and name in {"terminal_m3", "max_power_mw"}:
                continue
            _finite(name, value)
        if self.mwh_per_m3 == 0:
            raise ValueError("mwh_per_m3 must be positive")
        if self.initial_m3 > self.capacity_m3:
            raise ValueError("initial_m3 exceeds capacity_m3")
        if self.terminal_m3 is not None and self.terminal_m3 > self.capacity_m3:
            raise ValueError("terminal_m3 exceeds capacity_m3")


@dataclass(frozen=True)
class Interval:
    start: datetime
    end: datetime
    price_per_mwh: float
    inflow_m3s: float = 0.0

    def __post_init__(self) -> None:
        for name in ("start", "end"):
            value = getattr(self, name)
            if not isinstance(value, datetime) or value.utcoffset() is None:
                raise ValueError(f"{name} must be a timezone-aware datetime")
            object.__setattr__(self, name, value.astimezone(UTC))
        if self.end <= self.start:
            raise ValueError("interval duration must be positive")
        _finite("price_per_mwh", self.price_per_mwh, signed=True)
        _finite("inflow_m3s", self.inflow_m3s)

    @property
    def seconds(self) -> float:
        return (self.end - self.start).total_seconds()


@dataclass(frozen=True)
class Case:
    plant: Plant
    intervals: tuple[Interval, ...]
    currency: str = "NOK"

    def __post_init__(self) -> None:
        if self.currency not in ("NOK", "EUR"):
            raise ValueError("expected a NOK or EUR case")
        if not isinstance(self.plant, Plant):
            raise TypeError("case requires a Plant")
        object.__setattr__(self, "intervals", tuple(self.intervals))
        if not self.intervals:
            raise ValueError("at least one interval is required")
        for i, slot in enumerate(self.intervals):
            if not isinstance(slot, Interval):
                raise TypeError(f"interval {i + 1} is missing or invalid")
            if i and self.intervals[i - 1].end != slot.start:
                raise ValueError(f"interval {i + 1}: gap, overlap or duplicate timestamp")


@dataclass(frozen=True)
class Step:
    start: datetime
    end: datetime
    flow_m3s: float
    spill_m3s: float
    end_storage_m3: float
    power_mw: float
    energy_mwh: float
    revenue: float


@dataclass(frozen=True)
class Schedule:
    steps: tuple[Step, ...]
    objective: float  # Gross sales at the prices of the associated case.


class Status(StrEnum):
    OPTIMAL = "optimal"
    FEASIBLE = "feasible_limit"
    INFEASIBLE = "infeasible"
    FAILED = "failed"


@dataclass(frozen=True)
class Result:
    status: Status
    schedule: Schedule | None
    message: str
