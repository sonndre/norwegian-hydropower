"""Cross-check the continuous LP by exhausting small, integral water budgets."""

import json
import random
import unittest
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from itertools import product
from pathlib import Path

from hydropower.model import Case, Interval, Plant, Status
from hydropower.solver import solve
from hydropower.verify import verify

SEED = 20261217


def _case(rng, index):
    # Each combination of duration, endpoint mode and spill limit occurs six times.
    seconds = (900, 1800, 3600)[index % 3]
    step = timedelta(seconds=seconds)
    start = datetime(2025, 2, 1, tzinfo=UTC)
    units = rng.randint(1, 5)
    initial = rng.randint(0, units) * seconds
    target = rng.randint(0, units) * seconds if index % 2 else None
    plant = Plant(
        capacity_m3=units * seconds,
        initial_m3=initial,
        terminal_m3=target,
        max_flow_m3s=rng.randint(1, 3),
        mwh_per_m3=rng.choice((0.00025, 0.0005, 0.001)),
        max_spill_m3s=(index // 2) % 2,
    )
    intervals = tuple(
        Interval(
            start + t * step,
            start + (t + 1) * step,
            rng.choice((-40, 0, 15, 15, 70)),
            rng.randint(0, 3),
        )
        for t in range(rng.randint(2, 4))
    )
    return Case(plant, intervals)


def _best_revenue(case):
    # One volume unit is 1 m³/s over a whole step. In these units the balance
    # is a network flow with integral supplies and bounds. Its vertices are
    # integral, so enumerating integer rates includes a continuous LP optimum.
    plant = case.plant
    flows = range(int(plant.max_flow_m3s) + 1)
    spills = range(int(plant.max_spill_m3s) + 1)
    best = None

    def visit(t, stock, priced_volume):
        nonlocal best
        if t == len(case.intervals):
            allowed = plant.terminal_m3 is None or stock == plant.terminal_m3
            if allowed and (best is None or priced_volume > best):
                best = priced_volume
            return
        period = case.intervals[t]
        duration = (period.end - period.start).total_seconds()
        for flow, spill in product(flows, spills):
            after = stock + (period.inflow_m3s - flow - spill) * duration
            if 0 <= after <= plant.capacity_m3:
                visit(t + 1, after, priced_volume + period.price_per_mwh * flow * duration)

    visit(0, plant.initial_m3, 0)
    return None if best is None else best * plant.mwh_per_m3


class SolverOracleTests(unittest.TestCase):
    def check_case(self, case):
        expected = _best_revenue(case)
        result = solve(case)
        if expected is None:
            self.assertEqual(result.status, Status.INFEASIBLE)
            self.assertIsNone(result.schedule)
        else:
            self.assertEqual(result.status, Status.OPTIMAL, result.message)
            self.assertIsNotNone(result.schedule)
            checked = verify(case, result.schedule)
            self.assertAlmostEqual(checked.revenue, expected, delta=1e-6)

    def test_small_reservoirs_against_exhaustive_search(self):
        rng = random.Random(SEED)
        for index in range(72):
            case = _case(rng, index)
            with self.subTest(seed=SEED, index=index, case=case):
                try:
                    self.check_case(case)
                except Exception:
                    target = Path("build") / f"case-{SEED}-{index}.json"
                    target.parent.mkdir(exist_ok=True)
                    target.write_text(
                        json.dumps(asdict(case), default=str, indent=2), encoding="utf-8"
                    )
                    raise
