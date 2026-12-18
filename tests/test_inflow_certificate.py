"""Adversarial changes to otherwise valid two-stage certificates."""

import unittest
from dataclasses import replace
from math import fsum

from hydropower.inflow import example, experiment
from hydropower.inflow_verify import verify_policy
from hydropower.verify import VerificationError, verify


def _divert(dry, mwh):
    """Move dry hour 2 output to bypass without changing either stock boundary."""
    first, second = dry.schedule.steps
    generation = 1 - mwh  # One hour, with 1 MW per m³/s.
    changed = replace(
        second,
        flow_m3s=generation,
        spill_m3s=mwh,
        power_mw=generation,
        energy_mwh=generation,
        revenue=100 * generation,
    )
    return replace(dry.schedule, steps=(first, changed), objective=first.revenue + changed.revenue)


class InflowCertificateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.problem = example(1)
        cls.result = experiment(cls.problem)

    def test_fixed_and_perfect_information_are_mutually_exclusive(self):
        verify_policy(self.problem, self.result.perfect, perfect=True)
        with self.assertRaisesRegex(VerificationError, "fixed.*perfect"):
            verify_policy(self.problem, self.result.perfect, fixed=(0, 0), perfect=True)

    def test_recompute_cash_even_for_a_subtolerance_shortfall(self):
        policy = self.result.optimal
        dry, normal, wet = policy.branches
        # The omitted extra shortfall is under the MWh tolerance, but its
        # 180 NOK/MWh purchase costs 0.000009 NOK, above the cash tolerance.
        stale = replace(dry, schedule=_divert(dry, 5e-8))
        verify(self.problem.base, stale.schedule)
        with self.assertRaisesRegex(VerificationError, "dry net NOK"):
            verify_policy(self.problem, replace(policy, branches=(stale, normal, wet)))

    def test_tiny_probability_does_not_hide_bad_recourse(self):
        # Reweight a verified solution instead of relying on a solver to
        # mishandle a negligible objective coefficient.
        eps = 1e-12
        weights = eps, 2 * (1 - eps) / 3, (1 - eps) / 3
        cases = tuple(
            replace(s, probability=w) for s, w in zip(self.problem.scenarios, weights, strict=True)
        )
        rare = replace(self.problem, scenarios=cases)
        policy = self.result.optimal
        dry, normal, wet = policy.branches
        self.assertEqual(dry.commitment, (0, 2))
        # Use supporting prices that remain valid at the new probabilities.
        normal = replace(normal, water_value=(80, 80), delivery_value=(80, 80))
        wet = replace(wet, water_value=(0, 0), delivery_value=(30, 80))

        def reprice(branch):
            branches = (branch, normal, wet)
            expected = fsum(w * b.net_nok for w, b in zip(weights, branches, strict=True))
            return replace(policy, branches=branches, expected_nok=expected)

        valid = reprice(dry)
        verify_policy(rare, valid)
        # Physical replay and cash still balance, but spilling instead of
        # generating loses 180 NOK in Dry, only 1.8e-10 NOK in expectation.
        bad = replace(dry, schedule=_divert(dry, 1), shortfall=(0, 2), net_nok=-160)
        verify(rare.base, bad.schedule)
        forged = reprice(bad)
        self.assertAlmostEqual(valid.expected_nok, forged.expected_nok, delta=1e-9)
        with self.assertRaisesRegex(VerificationError, "dry recourse bound"):
            verify_policy(rare, forged)
