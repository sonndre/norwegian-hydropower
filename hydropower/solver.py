"""One continuous turbine. The LP columns are release, controlled spill and closing volume."""

from math import isfinite

import numpy as np
from scipy.optimize import linprog
from scipy.sparse import diags, eye, hstack

from .model import Case, Result, Schedule, Status, Step
from .verify import VerificationError, verify


def solve(case: Case) -> Result:
    plant = case.plant
    n = len(case.intervals)
    dt = np.array([s.seconds for s in case.intervals])
    prices = np.array([s.price_per_mwh for s in case.intervals], dtype=float)
    arrivals = np.array([s.inflow_m3s for s in case.intervals]) * dt
    arrivals[0] += plant.initial_m3

    # v_t + spill_t + S_{t+1} - S_t = inflow_t * seconds_t.
    # The opening stock is included in the first right-hand side.
    change = eye(n, format="csr")
    if n > 1:
        change = change - diags(np.ones(n - 1), -1)
    balance = hstack((eye(n), eye(n), change), format="csr")
    # A common positive rescaling leaves the maximizer unchanged. Target a
    # largest coefficient of 1e5 so even prices 1e12 times smaller remain
    # above the 1e-9 dual tolerance. Undo the scaling on the reported objective.
    price_scale = float(np.max(np.abs(prices))) / 1e5 or 1.0
    costs = np.r_[-prices / price_scale, np.zeros(2 * n)]
    rate = plant.max_flow_m3s
    if plant.max_power_mw is not None:
        rate = min(rate, plant.max_power_mw / (3600 * plant.mwh_per_m3))
    limits = np.r_[dt * rate, dt * plant.max_spill_m3s, np.full(n, plant.capacity_m3)]
    bounds = np.column_stack((np.zeros(3 * n), limits))
    if plant.terminal_m3 is not None:
        bounds[-1] = plant.terminal_m3

    try:
        raw = linprog(
            costs,
            A_eq=balance,
            b_eq=arrivals,
            bounds=bounds,
            method="highs",
            options={"dual_feasibility_tolerance": 1e-9},
        )
    except (ValueError, RuntimeError, ArithmeticError) as exc:
        return Result(Status.FAILED, None, str(exc))
    # SciPy can also use status 2 for an invalid HiGHS model.
    if raw.status == 2 and "model error" not in raw.message.lower():
        return Result(Status.INFEASIBLE, None, raw.message)
    if raw.status not in (0, 1) or (raw.status == 0 and not raw.success):
        return Result(Status.FAILED, None, raw.message)
    if (
        raw.x is None
        or np.shape(raw.x) != (3 * n,)
        or not np.isfinite(raw.x).all()
        or raw.fun is None
        or not isfinite(raw.fun)
    ):
        return Result(Status.FAILED, None, f"No usable primal solution. {raw.message}")

    steps = []
    for i, slot in enumerate(case.intervals):
        volume, spill, closing = (float(raw.x[i + j * n]) for j in range(3))
        energy = volume * plant.mwh_per_m3
        steps.append(
            Step(
                slot.start,
                slot.end,
                volume / slot.seconds,
                spill / slot.seconds,
                closing,
                energy / (slot.seconds / 3600),
                energy,
                energy * slot.price_per_mwh,
            )
        )
    schedule = Schedule(tuple(steps), -float(raw.fun) * price_scale * plant.mwh_per_m3)
    # A limit exit is not evidence of feasibility. Check the candidate before labelling it.
    try:
        verify(case, schedule)
    except VerificationError as exc:
        return Result(Status.FAILED, None, str(exc))
    return Result(Status.OPTIMAL if raw.status == 0 else Status.FEASIBLE, schedule, raw.message)
