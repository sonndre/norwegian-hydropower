"""A two-stage LP. Promise energy before inflow is known, then dispatch in each branch."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from math import fsum, isclose

import numpy as np
from scipy.optimize import linprog
from scipy.sparse import lil_matrix

from .inflow_model import Branch, Comparison, Policy, Problem, Scenario
from .inflow_verify import verify_comparison, verify_policy
from .model import Case, Interval, Plant, Schedule, Step
from .verify import VerificationError


def example(dry_percent: int = 25) -> Problem:
    """Invented prices and flows. Changing dry mass preserves a 2:1 normal-to-wet ratio."""
    if type(dry_percent) is not int or not 0 <= dry_percent <= 100:
        raise ValueError("dry_percent must be an integer from 0 to 100")
    plant = Plant(7200, 3600, 3600, 2, 1 / 3600, max_spill_m3s=1, max_power_mw=2)
    start = datetime(2000, 1, 1, tzinfo=UTC)
    branches = []
    dry = dry_percent / 100
    for name, probability, flows in (
        ("dry", dry, (0, 1)),
        ("normal", 2 * (1 - dry) / 3, (1, 1)),
        ("wet", (1 - dry) / 3, (1, 4)),
    ):
        if probability == 0:
            continue
        steps = tuple(
            Interval(start + timedelta(hours=i), start + timedelta(hours=i + 1), price, flows[i])
            for i, price in enumerate((50, 100))
        )
        branches.append(Scenario(name, probability, Case(plant, steps)))
    return Problem(tuple(branches), (30, 80), (100, 180))


def _optimize(problem: Problem, fixed: tuple[float, ...] | None = None) -> Policy:
    """Build the deterministic equivalent in MWh, with one shared vector of sales."""
    cases = problem.scenarios
    plant = problem.base.plant
    n, m = len(problem.base.intervals), len(cases)
    k = plant.mwh_per_m3
    dt = np.array([s.seconds for s in problem.base.intervals])
    cap = dt * plant.max_flow_m3s * k
    if plant.max_power_mw is not None:
        cap = np.minimum(cap, dt * plant.max_power_mw / 3600)
    prices = np.array([t.price_per_mwh for t in problem.base.intervals])
    # Columns: n common contracts, then [generation, bypass, stock, shortfall, surplus]
    # per scenario. Each row in a group spans n consecutive delivery intervals.
    size = n + 5 * m * n
    costs = np.zeros(size)
    costs[:n] = -prices
    bounds = np.zeros((size, 2))
    bounds[:n, 1] = cap
    if fixed is not None:
        bounds[:n, :] = np.array(fixed)[:, None]
    rhs = np.zeros(2 * m * n)
    A = lil_matrix((len(rhs), size))
    for j, s in enumerate(cases):
        g, b, v, u, x = (n + (5 * j + i) * n for i in range(5))
        bounds[g:b, 1] = cap
        bounds[b:v, 1] = dt * plant.max_spill_m3s * k
        bounds[v:u, 1] = plant.capacity_m3 * k
        bounds[u - 1, :] = plant.terminal_m3 * k
        bounds[u : x + n, 1] = np.inf
        costs[u:x] = s.probability * np.array(problem.buy)
        costs[x : x + n] = -s.probability * np.array(problem.sell)
        for t, slot in enumerate(s.case.intervals):
            water = 2 * j * n + t
            sale = water + n
            A[water, g + t] = A[water, b + t] = A[water, v + t] = 1
            rhs[water] = slot.inflow_m3s * dt[t] * k
            if t:
                A[water, v + t - 1] = -1
            else:
                rhs[water] += plant.initial_m3 * k
            A[sale, g + t] = A[sale, u + t] = 1
            A[sale, t] = A[sale, x + t] = -1

    raw = linprog(
        costs,
        A_eq=A.tocsr(),
        b_eq=rhs,
        bounds=bounds,
        method="highs",
        options={"dual_feasibility_tolerance": 1e-9},
    )
    if not raw.success or raw.status != 0 or raw.x is None or not np.isfinite(raw.x).all():
        raise VerificationError(f"no optimal inflow plan: {raw.message}")
    dual = raw.eqlin.marginals
    if dual is None or not np.isfinite(dual).all():
        raise VerificationError("no finite marginal values for inflow certificate")
    q = tuple(float(value) for value in raw.x[:n])
    branches = []
    for j, s in enumerate(cases):
        g, b, v, u, x = raw.x[n + j * 5 * n : n + (j + 1) * 5 * n].reshape(5, n).tolist()
        steps = []
        for i, t in enumerate(s.case.intervals):
            steps.append(
                Step(
                    t.start,
                    t.end,
                    g[i] / k / t.seconds,
                    b[i] / k / t.seconds,
                    v[i] / k,
                    g[i] * 3600 / t.seconds,
                    g[i],
                    g[i] * t.price_per_mwh,
                )
            )
        dispatch = Schedule(tuple(steps), fsum(step.revenue for step in steps))
        net = fsum(
            q[i] * p - u[i] * problem.buy[i] + x[i] * problem.sell[i] for i, p in enumerate(prices)
        )
        water, sale = (dual[2 * j * n : 2 * (j + 1) * n].reshape(2, n) / s.probability).tolist()
        # A clipped supporting price remains dual-feasible. The independent bound
        # check still has to close, including any rounding from this projection.
        z = tuple(min(problem.buy[i], max(problem.sell[i], sale[i])) for i in range(n))
        branches.append(
            Branch(s.name, q, dispatch, tuple(u), tuple(x), net, tuple(-y for y in water), z)
        )
    return Policy(tuple(branches), -float(raw.fun))


def experiment(problem: Problem) -> Comparison:
    """Only the perfect-information reference may choose separate contracts."""

    def known(s: Scenario) -> Policy:
        return _optimize(Problem((replace(s, probability=1.0),), problem.sell, problem.buy))

    forecast = known(Scenario("mean", 1, problem.mean_case()))
    mean = _optimize(problem, fixed=forecast.branches[0].commitment)
    optimal = _optimize(problem)
    clairvoyant = tuple(known(s).branches[0] for s in problem.scenarios)
    perfect = Policy(
        clairvoyant,
        fsum(
            s.probability * b.net_nok for s, b in zip(problem.scenarios, clairvoyant, strict=True)
        ),
    )
    result = Comparison(forecast, mean, optimal, perfect)
    verify_comparison(problem, result)
    return result


def lab_plans() -> list[dict]:
    """Verified LP optima for the 101 probability settings of the offline exercise."""
    plans = []
    for percent in range(101):
        problem = example(percent)
        result = experiment(problem)
        plan = result.optimal
        if percent == 20:
            # At the tie, display the larger optimal sale on every platform.
            fixed = (0.0, 2.0)
            plan = _optimize(problem, fixed)
            verify_policy(problem, plan, fixed=fixed)
            if not isclose(plan.expected_nok, result.optimal.expected_nok, abs_tol=1e-8):
                raise VerificationError("displayed threshold contract is no longer optimal")
        plans.append(
            {
                "mean": [round(x, 10) or 0.0 for x in result.mean.branches[0].commitment],
                "optimal": [round(x, 10) or 0.0 for x in plan.branches[0].commitment],
                "mean_nok": round(result.mean.expected_nok, 10),
                "optimal_nok": round(result.optimal.expected_nok, 10),
                "perfect_nok": round(result.perfect.expected_nok, 10),
            }
        )
    return plans
