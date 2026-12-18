"""Replay recourse and bound its value independently of the LP matrices and SciPy."""

from dataclasses import replace
from math import fsum, isclose, isfinite

from .inflow_model import Branch, Comparison, Policy, Problem, Scenario
from .verify import VerificationError, verify


def _check(label: str, a: float, b: float) -> None:
    if not (isfinite(a) and isfinite(b) and isclose(a, b, abs_tol=1e-7, rel_tol=1e-10)):
        raise VerificationError(f"{label}: {a} differs from {b}")


def _branch(problem: Problem, scenario: Scenario, result: Branch) -> float:
    """Reconstruct the cash ledger using only actual output and promised MWh."""
    if result.name != scenario.name:
        raise VerificationError("scenario name or order changed")
    verify(scenario.case, result.schedule)
    lines = []
    plant = scenario.case.plant
    for i, (t, r, q, short, excess) in enumerate(
        zip(
            scenario.case.intervals,
            result.schedule.steps,
            result.commitment,
            result.shortfall,
            result.surplus,
            strict=True,
        )
    ):
        limit = plant.max_flow_m3s * t.seconds * plant.mwh_per_m3
        if plant.max_power_mw is not None:
            limit = min(limit, plant.max_power_mw * t.seconds / 3600)
        _check("commitment limit", q, min(max(0, q), limit))
        delivered = r.flow_m3s * t.seconds * plant.mwh_per_m3
        missing, extra = max(0, q - delivered), max(0, delivered - q)
        _check("shortfall", short, missing)
        _check("surplus", excess, extra)
        lines.append(q * t.price_per_mwh + problem.sell[i] * extra - problem.buy[i] * missing)
    net = fsum(lines)
    _check(f"{scenario.name} net NOK", result.net_nok, net)
    return net


def _bound(problem: Problem, policy: Policy, *, fixed: bool, perfect: bool) -> float:
    """Upper bound from marginal water and delivery values. See docs/inflow.md."""
    plant = problem.base.plant
    k = plant.mwh_per_m3
    parts = []
    for i, t in enumerate(problem.base.intervals):
        cap = min(
            plant.max_flow_m3s * t.seconds * k,
            plant.max_power_mw * t.seconds / 3600
            if plant.max_power_mw is not None
            else float("inf"),
        )
        residual = []
        for s, b in zip(problem.scenarios, policy.branches, strict=True):
            y = b.water_value[i]
            z = b.delivery_value[i]
            # At any sell <= z <= buy, imbalance cash never exceeds z*(g-q).
            if not isfinite(y) or not problem.sell[i] <= z <= problem.buy[i]:
                raise VerificationError("invalid supporting prices")
            inflow = s.case.intervals[i].inflow_m3s * t.seconds * k
            available = inflow + (plant.initial_m3 * k if i == 0 else 0)
            terms = (
                y * available
                + max(0, z - y) * cap
                + max(0, -y) * plant.max_spill_m3s * t.seconds * k
            )
            if i + 1 == len(problem.base.intervals):
                terms -= y * plant.terminal_m3 * k
            else:
                terms += max(0, b.water_value[i + 1] - y) * plant.capacity_m3 * k
            parts.append(s.probability * terms)
            slope = s.probability * (t.price_per_mwh - z)
            if fixed:
                parts.append(slope * b.commitment[i])
            elif perfect:
                parts.append(max(0, slope) * cap)
            else:
                residual.append(slope)
        # A common contract maximizes the weighted sum only once, outside the branches.
        parts.append(max(0, fsum(residual)) * cap)
    return fsum(parts)


def verify_policy(
    problem: Problem,
    policy: Policy,
    *,
    fixed: tuple[float, ...] | None = None,
    perfect: bool = False,
) -> None:
    if fixed is not None and perfect:
        raise VerificationError("a fixed commitment cannot use perfect information")
    n = len(problem.base.intervals)
    if len(policy.branches) != len(problem.scenarios):
        raise VerificationError("missing or duplicate outcome")
    common = policy.branches[0].commitment if fixed is None else fixed
    values = []
    for scenario, result in zip(problem.scenarios, policy.branches, strict=True):
        if any(
            len(v) != n
            for v in (
                result.commitment,
                result.shortfall,
                result.surplus,
                result.water_value,
                result.delivery_value,
            )
        ):
            raise VerificationError("wrong number of delivery intervals")
        if not perfect and result.commitment != common:
            raise VerificationError("commitment was changed after observing inflow")
        net = _branch(problem, scenario, result)
        # A tiny probability must never mask bad dispatch in that branch.
        single = replace(problem, scenarios=(replace(scenario, probability=1.0),))
        bound = _bound(single, Policy((result,), net), fixed=not perfect, perfect=perfect)
        _check(f"{scenario.name} recourse bound", net, bound)
        values.append(scenario.probability * net)
    actual = fsum(values)
    _check("expected net NOK", policy.expected_nok, actual)
    _check(
        "optimality bound",
        actual,
        _bound(problem, policy, fixed=fixed is not None, perfect=perfect),
    )


def verify_comparison(problem: Problem, result: Comparison) -> None:
    deterministic = Problem((Scenario("mean", 1, problem.mean_case()),), problem.sell, problem.buy)
    verify_policy(deterministic, result.mean_plan)
    verify_policy(problem, result.mean, fixed=result.mean_plan.branches[0].commitment)
    verify_policy(problem, result.optimal)
    verify_policy(problem, result.perfect, perfect=True)
    if result.vss < -1e-7 or result.evpi < -1e-7:
        raise VerificationError("expected payoff ordering violated")
