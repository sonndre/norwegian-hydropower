"""Small analytic cases for the independent 96-quarter certificate."""

import unittest
from dataclasses import astuple
from fractions import Fraction
from types import SimpleNamespace
from unittest.mock import patch

from hydropower.ramp_bounds import certify
from hydropower.verify import VerificationError

FLAT = (4.0,) * 97
CONSTANT = (Fraction(-2),) * 96
FIRST = (Fraction(8),) + (Fraction(0),) * 95


class RampBoundsTests(unittest.TestCase):
    def test_ties_preserve_all_possible_first_quarter_sales(self):
        # Constant forecast fixes revenue at -192 EUR. With a 4 MW/h ramp,
        # boundary 1 can lie anywhere from 3 to 5 MW, giving 7 to 9 EUR.
        # The opposite deviation at boundary 3 restores terminal inventory.
        best = (4.0, 5.0, 4.0, 3.0) + (4.0,) * 93
        bounds = certify(4, FLAT, best, CONSTANT, FIRST)
        for value in astuple(bounds):
            self.assertIsInstance(value, Fraction)
        self.assertEqual((bounds.forecast_lower, bounds.forecast_upper), (-192, -192))
        self.assertLessEqual(bounds.hindsight_lower, 9)
        self.assertLessEqual(9, bounds.hindsight_upper)
        self.assertLessEqual(bounds.hindsight_upper - bounds.hindsight_lower, Fraction(1, 10000))
        self.assertEqual(bounds.witness_realized, 8)
        self.assertEqual((bounds.realized_lower, bounds.realized_upper), (7, 9))

    def test_feasible_but_suboptimal_witness_rejected(self):
        with self.assertRaisesRegex(VerificationError, "optimum"):
            certify(4, FLAT, FLAT, FIRST, CONSTANT)

    def test_bad_witnesses_fail_before_relaxation(self):
        # Both ends of the 0 to 8 MW quarter have 32 MWh. Its midpoint has 32.25.
        overflow = (4.0, 2.0) + (0.0,) * 16 + (8.0,) * 16 + (6.0,) + (4.0,) * 62
        for bad, message in (
            (overflow, "interior stock"),
            ((4.0, 10.0, -2.0) + FLAT[3:], "turbine"),
            ((4.0, 9.0, 0.0, 3.0) + FLAT[4:], "ramp"),
            (FLAT[:48] + (5.0,) + FLAT[49:], "energy"),
            (FLAT[:-1] + (5.0,), "endpoint"),
            (FLAT[:-1] + (float("nan"),), "finite"),
        ):
            with self.subTest(error=message), self.assertRaisesRegex(VerificationError, message):
                certify(32, bad, FLAT, FIRST, FIRST)

    def test_failed_solver_or_incomplete_dual_rejected(self):
        failed = SimpleNamespace(success=False, status=1, message="limit")
        partial = SimpleNamespace(
            success=True, status=0, x=[0.0] * 95, ineqlin=SimpleNamespace(marginals=[0.0])
        )
        for result, message in ((failed, "relaxation failed"), (partial, "multipliers")):
            with (
                patch("hydropower.ramp_bounds.linprog", return_value=result),
                self.assertRaisesRegex(VerificationError, message),
            ):
                certify(4, FLAT, FLAT, CONSTANT, FIRST)
