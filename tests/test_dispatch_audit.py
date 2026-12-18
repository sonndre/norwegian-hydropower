"""Synthetic cross-checks. No study files or market data are used."""

import random
import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta

from hydropower.bounds import optimum
from hydropower.dispatch_audit import audit_dispatch
from hydropower.experiment import flat
from hydropower.model import Case, Interval, Plant, Schedule, Status, Step
from hydropower.solver import solve
from hydropower.verify import VerificationError, settle


def _case(prices, minutes=60, capacity=32, opening=None, terminal=None):
    volume = 3600 * capacity
    initial = volume / 2 if opening is None else 3600 * opening
    target = volume / 2 if terminal is None else 3600 * terminal
    plant = Plant(volume, initial, target, 10, 1 / 3600, max_power_mw=10)
    start = datetime(2025, 1, 1, tzinfo=UTC)
    dt = timedelta(minutes=minutes)
    return Case(
        plant,
        tuple(Interval(start + i * dt, start + (i + 1) * dt, p, 4) for i, p in enumerate(prices)),
    )


def _all_openings(predicted, observed, minutes, terminal):
    """Backward DP from a fixed target. Missing states cannot reach the target."""
    # Volumes in quarter-MWh. A vertex can release 0..40 units in an
    # hour or 0..10 in a quarter. Keep all ties at every storage state.
    q = minutes // 15
    future = {int(4 * terminal): (0, 0, 0)}
    for p, a in zip(reversed(predicted), reversed(observed), strict=True):
        prior = {}
        for stock in range(129):
            choices = []
            for sale in range(10 * q + 1):
                end = stock + 4 * q - sale
                if end in future:
                    value, low, high = future[end]
                    choices.append((value + sale * p, low + sale * a, high + sale * a))
            if choices:
                best = max(choices)[0]
                lo = min(x for score, x, _ in choices if score == best)
                hi = max(y for score, _, y in choices if score == best)
                prior[stock] = best, lo, hi
        future = prior
    return {stock / 4: tuple(v / 4 for v in result) for stock, result in future.items()}


class DispatchAuditTests(unittest.TestCase):
    def _check_openings(self, predicted, observed, minutes, openings, terminal):
        expected = _all_openings(predicted, observed, minutes, terminal)
        for opening in openings:
            with self.subTest(
                n=len(predicted), minutes=minutes, opening=opening, terminal=terminal
            ):
                f = _case(predicted, minutes, opening=opening, terminal=terminal)
                a = _case(observed, minutes, opening=opening, terminal=terminal)
                result = solve(f)
                if opening not in expected:
                    self.assertEqual(result.status, Status.INFEASIBLE)
                    with self.assertRaisesRegex(VerificationError, "unreachable"):
                        audit_dispatch(f, a, flat(_case(observed, minutes)))
                else:
                    self.assertEqual(result.status, Status.OPTIMAL)
                    checked = audit_dispatch(f, a, settle(f, result.schedule, a))
                    self.assertEqual(
                        (checked.optimum, checked.low, checked.high), expected[opening]
                    )

    def test_rolling_openings_and_unreachable_targets_against_backward_dp(self):
        rng = random.Random(2501)
        for n, minutes in ((1, 15), (1, 60), (24, 15), (48, 60)):
            predicted = [rng.randint(-2, 2) for _ in range(n)]
            observed = [rng.randint(-9, 9) for _ in range(n)]
            # Include both sides of the one-period reachability boundaries.
            openings = (*range(33), 0.25, 11.75, 14.75, 17.5, 17.75, 22.25, 31.75)
            self._check_openings(predicted, observed, minutes, openings, 16)

    def test_fixed_midnight_targets_against_backward_dp(self):
        # Eight hours let even an empty store fill completely. One quarter
        # allows only a small change, so many targets must be rejected.
        prices = [4, 4, -1, 0, -3, 4, -1, 3]
        actual = [-2, 1, 5, 1, 0, 2, -2, 3]
        for target in (*range(33), 0.25, 14.5, 31.75):
            self._check_openings(prices, actual, 60, {0, 16, target, 32}, target)
            self._check_openings([2], [-1], 15, (16,), target)

    def test_endpoints_must_be_fixed_on_grid_and_match(self):
        base = _case([1, 2])
        free = replace(base, plant=replace(base.plant, terminal_m3=None))
        with self.assertRaisesRegex(VerificationError, "fixed terminal"):
            audit_dispatch(free, free, solve(free).schedule)
        for case in (_case([1, 2], opening=16.125), _case([1, 2], terminal=16.125)):
            with self.assertRaisesRegex(VerificationError, "0.25 MWh"):
                audit_dispatch(case, case, solve(case).schedule)
        for other in (_case([1, 2], opening=15), _case([1, 2], terminal=15)):
            with self.assertRaises(VerificationError):
                audit_dispatch(other, base, solve(base).schedule)

    def test_feasible_but_suboptimal_plan_is_rejected(self):
        forecast = _case([0, 0.0001], 15)
        actual = _case([100, 0], 15)
        # Flat is physically valid and earns more at realized prices, but it
        # loses one tick on the forecast that was available at commitment.
        with self.assertRaisesRegex(VerificationError, "optimal"):
            audit_dispatch(forecast, actual, flat(actual), ticks_per_unit=10_000)

    def test_quarter_hour_negative_price_tie_and_fractional_dispatch(self):
        forecast = _case([-1, -1], 15)
        actual = _case([-0.01, 0.02], 15)
        a, b = actual.intervals
        rows = (
            Step(a.start, a.end, 3.5, 0, 16 * 3600 + 450, 3.5, 0.875, -0.00875),
            Step(b.start, b.end, 4.5, 0, 16 * 3600, 4.5, 1.125, 0.0225),
        )
        result = audit_dispatch(forecast, actual, Schedule(rows, 0.01375))
        self.assertEqual(result.optimum, -2)
        self.assertEqual(result.low, -0.02)
        self.assertEqual(result.high, 0.04)

    def test_three_hour_peak_limited_by_initial_water_or_free_space_at_the_end(self):
        # In three hours we can turbine at most 30 MWh. The early peak
        # has 12 MWh of inflow plus the initial stock. For a late peak,
        # the same limit follows from the space above the terminal stock.
        prices = [1.0001] * 12 + [0] * 84
        for capacity, mwh in ((16, 20), (32, 28), (64, 30)):
            for p in (prices, prices[::-1]):
                with self.subTest(capacity=capacity, first_price=p[0]):
                    case = _case(p, 15, capacity)
                    result = audit_dispatch(case, case, solve(case).schedule, ticks_per_unit=10_000)
                    self.assertEqual(result.optimum, mwh * 10_001 / 10_000)
                    self.assertEqual(result.low, result.optimum)
                    self.assertEqual(result.high, result.optimum)

    def test_wrong_prices_or_plant_must_not_get_a_certificate(self):
        case = _case([1, 1])
        with self.assertRaises(VerificationError):
            audit_dispatch(case, case, replace(flat(case), objective=0))
        with self.assertRaises(VerificationError):
            audit_dispatch(case, _case([1, 1], 15), flat(case))
        for wrong in (
            _case([1, 1], 30),
            _case([1, 0.001]),
            replace(case, plant=replace(case.plant, max_spill_m3s=1)),
            replace(case, plant=replace(case.plant, capacity_m3=33 * 3600)),
        ):
            with self.subTest(case=wrong), self.assertRaises(VerificationError):
                audit_dispatch(wrong, wrong, flat(wrong))

    def test_hourly_and_repeated_quarters_match_slow_dynamic_program(self):
        rng = random.Random(2425)
        for n in (2, 6, 23, 24, 25):
            for sample in range(4):
                predicted = [rng.randint(-2, 2) for _ in range(n)]
                observed = [rng.randint(-8, 8) for _ in range(n)]
                expected = optimum(predicted, observed)
                # With constant prices and inflows inside an hour, any
                # feasible hourly release can be spread evenly over quarters.
                for k in (1, 4):
                    with self.subTest(n=n, sample=sample, periods_per_hour=k):
                        f = _case([p for p in predicted for _ in range(k)], 60 // k)
                        a = _case([p for p in observed for _ in range(k)], 60 // k)
                        schedule = settle(f, solve(f).schedule, a)
                        checked = audit_dispatch(f, a, schedule)
                        self.assertEqual(
                            (checked.optimum, checked.low, checked.high),
                            expected,
                        )
