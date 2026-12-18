"""Maximize gross sales with continuous, piecewise linear turbine power."""

from itertools import pairwise
from math import fsum, isfinite

import numpy as np
from scipy.optimize import linprog
from scipy.sparse import eye, vstack

from .model import Case, Schedule, Step
from .ramp_check import STOCK_TOL_MWH, RampPlan, rating, verify_plan
from .verify import VerificationError


def _averages(case: Case, nodes: tuple[float, ...]) -> Schedule:
    """Convert instantaneous MW into the ordinary release and settlement contract."""
    stock = case.plant.initial_m3
    steps = []
    for slot, (a, b) in zip(case.intervals, pairwise(nodes), strict=True):
        power = (a + b) / 2
        flow = power / (3600 * case.plant.mwh_per_m3)
        stock = fsum((stock, slot.inflow_m3s * slot.seconds, -flow * slot.seconds))
        energy = power * (slot.seconds / 3600)
        steps.append(
            Step(slot.start, slot.end, flow, 0, stock, power, energy, energy * slot.price_per_mwh)
        )
    return Schedule(tuple(steps), fsum(s.revenue for s in steps))


def _check_bound(raw, cost, balance, arrivals, rows, limits, box, sales):
    """Bound negative sales on the final relaxation, including any dual residual."""
    y = getattr(getattr(raw, "eqlin", None), "marginals", None)
    mu = getattr(getattr(raw, "ineqlin", None), "marginals", None)
    if (
        np.shape(y) != arrivals.shape
        or np.shape(mu) != (len(limits),)
        or not np.isfinite(y).all()
        or not np.isfinite(mu).all()
    ):
        raise VerificationError("invalid ramp LP multipliers")
    mu = np.minimum(mu, 0)
    residual = cost - y @ balance - mu @ rows
    lo, hi = np.transpose(box)
    lower = fsum((*(y * arrivals), *(mu * limits), *np.minimum(lo * residual, hi * residual)))
    if not isfinite(lower) or abs(sales + lower) > 1e-6 or abs(sales + raw.fun) > 1e-6:
        raise VerificationError("ramp sales disagree with the LP objective or its dual bound")


def optimize(case: Case, previous_mw: float, final_mw: float, mw_per_hour: float) -> RampPlan:
    """Start with boundary storage constraints and add cuts at violated extrema."""
    maximum = rating(case, previous_mw, final_mw, mw_per_hour)
    n = len(case.intervals)
    k = case.plant.mwh_per_m3
    capacity = case.plant.capacity_m3 * k
    h = np.array([s.seconds / 3600 for s in case.intervals])
    arrivals = np.array([s.inflow_m3s * s.seconds * k for s in case.intervals])
    prices = np.array([s.price_per_mwh for s in case.intervals])

    # Each block indexes n+1 boundaries. Stored water is in energy units (MWh).
    identity = eye(2 * (n + 1), format="csr")
    power, water = identity[: n + 1], identity[n + 1 :]
    delta = power[1:] - power[:-1]
    energy = (power[:-1] + power[1:]).multiply(h[:, None] / 2)
    balance = water[1:] - water[:-1] + energy
    cost = -prices @ energy
    constraints = [delta, -delta]
    limits = list(np.tile(h * mw_per_hour, 2))
    initial = case.plant.initial_m3 * k
    terminal = case.plant.terminal_m3 * k
    box = [(previous_mw, previous_mw)] + [(0, maximum)] * (n - 1) + [(final_mw, final_mw)]
    box += [(initial, initial)] + [(0, capacity)] * (n - 1) + [(terminal, terminal)]

    for iteration in range(50):
        rows = vstack(constraints, format="csr")
        raw = linprog(
            cost,
            A_ub=rows,
            b_ub=limits,
            A_eq=balance,
            b_eq=arrivals,
            bounds=box,
            method="highs",
            options={"primal_feasibility_tolerance": 1e-10, "dual_feasibility_tolerance": 1e-9},
        )
        if not raw.success or raw.status != 0:
            raise VerificationError(f"ramp scheduling failed: {raw.message}")
        if (
            np.shape(raw.x) != (len(box),)
            or not np.isfinite(raw.x).all()
            or raw.fun is None
            or not isfinite(raw.fun)
        ):
            raise VerificationError("invalid ramp solution")
        nodes = tuple(map(float, raw.x[: n + 1]))
        schedule = _averages(case, nodes)
        stocks = [initial, *(s.end_storage_m3 * k for s in schedule.steps)]
        if np.max(np.abs(raw.x[n + 1 :] - stocks)) > STOCK_TOL_MWH:
            raise VerificationError("inconsistent ramp LP storage")
        for i, (a, b) in enumerate(pairwise(nodes)):
            incoming = arrivals[i] / h[i]
            if not min(a, b) < incoming < max(a, b):
                continue
            u = (incoming - a) / (b - a)
            # The triangle between inflow and generation up to their crossing.
            level = stocks[i] + h[i] * u * (incoming - a) / 2
            if -STOCK_TOL_MWH <= level <= capacity + STOCK_TOL_MWH:
                continue
            # At a fixed fraction u the stock constraint is linear in S_i, P_i and P_(i+1).
            row = water[i] - h[i] * (u * power[i] + u**2 / 2 * delta[i])
            constraints.append(row if level > capacity else -row)
            limits.append(capacity - u * arrivals[i] if level > capacity else u * arrivals[i])
        if len(limits) == rows.shape[0]:
            plan = RampPlan(nodes, schedule, iteration)
            verify_plan(case, previous_mw, final_mw, mw_per_hour, plan)
            _check_bound(raw, cost, balance, arrivals, rows, limits, box, schedule.objective)
            return plan
    raise VerificationError("continuous storage check did not converge in 50 LP solves")
