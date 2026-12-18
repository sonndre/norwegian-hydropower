"""Analytic checks for linear boundary power and quadratic reservoir stock."""

import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from itertools import product
from unittest.mock import patch

from scipy.optimize import linprog

from hydropower.model import Case, Interval, Plant, Schedule, Step
from hydropower.ramp import optimize, verify_plan
from hydropower.verify import VerificationError, settle, verify


def _case(prices, stock, *, terminal=None, minutes=None):
    final = stock if terminal is None else terminal
    plant = Plant(32 * 3600, stock * 3600, final * 3600, 10, 1 / 3600, max_power_mw=10)
    start = datetime(2026, 1, 1, tzinfo=UTC)
    intervals = []
    for price, duration in zip(prices, minutes or (15,) * len(prices), strict=True):
        end = start + timedelta(minutes=duration)
        intervals.append(Interval(start, end, price, 4))
        start = end
    return Case(plant, tuple(intervals), "EUR")


class RampExampleTests(unittest.TestCase):
    def test_a_feasible_path_alone_does_not_certify_sales(self):
        def corrupt_duals(*args, **kwargs):
            result = linprog(*args, **kwargs)
            result.eqlin.marginals[:] = 0
            result.ineqlin.marginals[:] = 0
            return result

        with (
            patch("hydropower.ramp.linprog", side_effect=corrupt_duals),
            self.assertRaisesRegex(VerificationError, "dual bound"),
        ):
            optimize(_case((40, 43, 46), 16), 4, 4, 4)

    def test_effective_rating_and_nonunit_conversion(self):
        case = _case((40, 43, 46), 16)
        # Same stock and inflow in energy units, twice the yield per cubic metre.
        for flow, rating in ((10, 5), (2.5, None)):
            plant = Plant(32 * 1800, 16 * 1800, 16 * 1800, flow, 1 / 1800, max_power_mw=rating)
            scaled = replace(
                case, plant=plant, intervals=tuple(replace(s, inflow_m3s=2) for s in case.intervals)
            )
            plan = optimize(scaled, 4, 4, 32)
            self._close(plan.boundary_mw, (4, 3, 5, 4))
            self.assertAlmostEqual(verify(scaled, plan.schedule).released_m3, 5400)

    def _close(self, actual, expected):
        for a, b in zip(actual, expected, strict=True):
            self.assertAlmostEqual(a, b, delta=1e-7)

    def test_symmetric_peak_and_dip_with_positive_and_negative_prices(self):
        # Conservation leaves (4, 4−x, 4+x, 4) or its reflection. The middle
        # slope is 8x MW/h and the interior stock excursion is 3x/16 MWh.
        for rate, shift, sign in product(
            (0, 1, 4, 16, 20, 21, 22, 32, 60), (-100, 0, 100), (1, -1)
        ):
            with self.subTest(rate=rate, shift=shift, sign=sign):
                prices = tuple(p + shift for p in (40, 43, 46)[::sign])
                case = _case(prices, 31.5 if sign == 1 else 0.5)
                plan = optimize(case, 4, 4, rate)
                verify_plan(case, 4, 4, rate, plan)
                x = min(4, rate / 8, 8 / 3)
                self._close(plan.boundary_mw, (4, 4 - sign * x, 4 + sign * x, 4))
                self.assertAlmostEqual(plan.schedule.objective, 129 + 3 * shift + 0.75 * x)
                if rate == 32:
                    self.assertGreater(plan.rounds, 0)

    def test_reverse_prices_revalue_the_same_energy(self):
        forecast = _case((40, 43, 46), 31.5)
        actual = _case((46, 43, 40), 31.5)
        schedule = optimize(forecast, 4, 4, 32).schedule
        settled = settle(forecast, schedule, actual)
        self._close((s.energy_mwh for s in settled.steps), (2 / 3, 1, 4 / 3))
        self.assertAlmostEqual(schedule.objective, 131)
        self.assertAlmostEqual(settled.objective, 127)
        self.assertAlmostEqual(verify(actual, settled).released_m3, 10_800)

    def test_asymmetric_dip_binds_one_quarter_into_the_middle_interval(self):
        # At u=1/4 the stock for (8, 4+x, 2−x, 4) equals 11(1−x)/64.
        # Sales increase as 131.25 + 0.75x. The feasible x=1 is optimal.
        case = _case((46, 43, 40), 21 / 32)
        plan = optimize(case, 8, 4, 32)
        verify_plan(case, 8, 4, 32, plan)
        self.assertGreater(plan.rounds, 0)
        self._close(plan.boundary_mw, (8, 5, 1, 4))
        self._close((s.energy_mwh for s in plan.schedule.steps), (13 / 8, 6 / 8, 5 / 8))
        self._close(
            (s.end_storage_m3 / 3600 for s in plan.schedule.steps), (1 / 32, 9 / 32, 21 / 32)
        )
        self.assertAlmostEqual(plan.schedule.objective, 132)

    def test_forged_path_passes_boundaries_and_midpoints_but_runs_dry(self):
        # At x=7/6, middle stock is zero at u=1/2 but −3/104 MWh at u=7/26.
        # A constant price keeps the cash identical to any feasible optimum.
        case = _case((40, 40, 40), 21 / 32)
        valid = optimize(case, 8, 4, 32)
        steps = tuple(
            Step(t.start, t.end, mw, 0, stock * 3600, mw, mw / 4, 10 * mw)
            for t, mw, stock in zip(
                case.intervals, (79 / 12, 3, 29 / 12), (1 / 96, 25 / 96, 21 / 32), strict=True
            )
        )
        schedule = Schedule(steps, 120)
        self.assertAlmostEqual(verify(case, schedule).revenue, 120)
        forged = replace(valid, boundary_mw=(8, 31 / 6, 5 / 6, 4), schedule=schedule)
        with self.assertRaisesRegex(VerificationError, "continuous storage"):
            verify_plan(case, 8, 4, 32, forged)

    def test_single_quarter_exact_contact_and_impossibility(self):
        # A 0→8 MW ramp adds 0.25 MWh by the midpoint, then returns it.
        case = _case((40,), 31.75)
        self.assertAlmostEqual(optimize(case, 0, 8, 32).schedule.objective, 40)
        for opening, left, right, rate in ((31.9, 0, 8, 32), (0.1, 8, 0, 32), (16, 0, 8, 31)):
            with self.subTest(stock=opening), self.assertRaises(VerificationError):
                optimize(_case((40,), opening), left, right, rate)

    def test_mixed_durations_and_nonmatching_stocks(self):
        # Both slopes are exactly 8 MW/h. Negative prices apply to the first 2 MWh.
        case = _case((-8, 12), 16, terminal=15.25, minutes=(30, 15))
        plan = optimize(case, 2, 8, 8)
        self._close(plan.boundary_mw, (2, 6, 8))
        self._close((s.power_mw for s in plan.schedule.steps), (4, 7))
        self._close((s.energy_mwh for s in plan.schedule.steps), (2, 1.75))
        totals = verify(case, plan.schedule)
        self._close(
            (totals.revenue, totals.released_m3, totals.final_storage_m3), (5, 13_500, 54_900)
        )

    def test_reject_unsupported_cases_and_invalid_limits(self):
        case = _case((40,), 16)
        for plant in (replace(case.plant, terminal_m3=None), replace(case.plant, max_spill_m3s=1)):
            with self.assertRaises(ValueError):
                optimize(replace(case, plant=plant), 4, 4, 32)
        for args in ((4, 4, -1), (4, 4, float("nan")), (-1, 4, 32), (4, 11, 32)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                optimize(case, *args)
