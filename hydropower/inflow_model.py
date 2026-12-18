"""Inputs and immutable evidence for a two-stage, price-taking water experiment."""

from dataclasses import dataclass, replace
from math import fsum

from .model import Case, Schedule, _finite


@dataclass(frozen=True)
class Scenario:
    name: str
    probability: float
    case: Case

    def __post_init__(self) -> None:
        _finite("probability", self.probability)
        if not isinstance(self.name, str) or not self.name.strip() or not 0 < self.probability <= 1:
            raise ValueError("each named scenario needs positive probability")
        if not isinstance(self.case, Case):
            raise TypeError("scenario requires a Case")


@dataclass(frozen=True)
class Problem:
    scenarios: tuple[Scenario, ...]
    sell: tuple[float, ...]  # Price received per MWh in excess of the contract.
    buy: tuple[float, ...]  # Price paid per missing MWh.

    def __post_init__(self) -> None:
        for field in ("scenarios", "sell", "buy"):
            object.__setattr__(self, field, tuple(getattr(self, field)))
        if any(not isinstance(s, Scenario) for s in self.scenarios):
            raise TypeError("expected inflow scenarios")
        if not self.scenarios or len({s.name for s in self.scenarios}) != len(self.scenarios):
            raise ValueError("need nonempty, uniquely named inflow scenarios")
        for s in self.scenarios:
            case = s.case
            if case.currency != "NOK" or case.plant.terminal_m3 is None:
                raise ValueError("need NOK prices and a fixed terminal stock")
            if case.plant != self.base.plant or len(case.intervals) != len(self.base.intervals):
                raise ValueError("every scenario must use the same plant and horizon")
            for slot, ref in zip(case.intervals, self.base.intervals, strict=True):
                if (slot.start, slot.end, slot.price_per_mwh) != (
                    ref.start,
                    ref.end,
                    ref.price_per_mwh,
                ):
                    raise ValueError("only inflow may vary across scenarios")
        if abs(fsum(s.probability for s in self.scenarios) - 1) > 1e-12:
            raise ValueError("probabilities must sum to one")
        for t, low, high in zip(self.base.intervals, self.sell, self.buy, strict=True):
            _finite("sell", low, signed=True)
            _finite("buy", high, signed=True)
            if not low < t.price_per_mwh < high:
                raise ValueError("require finite prices with sell < forward < buy")

    @property
    def base(self) -> Case:
        return self.scenarios[0].case

    def mean_case(self) -> Case:
        intervals = tuple(
            replace(
                t,
                inflow_m3s=fsum(
                    s.probability * s.case.intervals[i].inflow_m3s for s in self.scenarios
                ),
            )
            for i, t in enumerate(self.base.intervals)
        )
        return replace(self.base, intervals=intervals)


@dataclass(frozen=True)
class Branch:
    name: str
    commitment: tuple[float, ...]  # MWh sold before revelation
    schedule: Schedule  # Physical generation valued at forward prices for physical replay
    shortfall: tuple[float, ...]
    surplus: tuple[float, ...]
    net_nok: float
    water_value: tuple[float, ...]  # Supporting prices used to check optimality
    delivery_value: tuple[float, ...]


@dataclass(frozen=True)
class Policy:
    branches: tuple[Branch, ...]
    expected_nok: float


@dataclass(frozen=True)
class Comparison:
    mean_plan: Policy  # Deterministic mean-inflow optimum, prior to re-evaluation
    mean: Policy  # Its fixed commitment evaluated in the original branches
    optimal: Policy
    perfect: Policy

    @property
    def vss(self) -> float:
        return self.optimal.expected_nok - self.mean.expected_nok

    @property
    def evpi(self) -> float:
        return self.perfect.expected_nok - self.optimal.expected_nok
