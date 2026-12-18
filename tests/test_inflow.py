"""Boundary cases, information flow and physical evidence in the two-stage LP."""

import unittest
from dataclasses import replace
from datetime import timedelta
from unittest.mock import patch

from hydropower.inflow import example, experiment
from hydropower.inflow_report import ledger
from hydropower.inflow_verify import verify_policy
from hydropower.verify import VerificationError


class InflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = example()
        cls.result = experiment(cls.p)

    def test_probability_inputs(self):
        dry, normal, wet = self.p.scenarios
        for d in (-1, 101, 0.5, True):
            with self.subTest(d=d), self.assertRaises(ValueError):
                example(d)
        for prob in (0, -1, True, "0.25", 0.2, float("nan"), float("inf")):
            with self.subTest(prob=prob), self.assertRaises(ValueError):
                replace(self.p, scenarios=(replace(dry, probability=prob), normal, wet))
        for scenarios in ((), (dry, normal, dry)):
            with self.assertRaises(ValueError):
                replace(self.p, scenarios=scenarios)

    def test_known_prices_and_common_plant_are_required(self):
        dry, *others = self.p.scenarios
        c = dry.case
        first, last = c.intervals
        for case in (
            replace(c, currency="EUR"),
            replace(c, plant=replace(c.plant, terminal_m3=None)),
            replace(c, plant=replace(c.plant, initial_m3=0)),
            replace(c, intervals=(first,)),
            replace(c, intervals=(first, replace(last, price_per_mwh=101))),
            replace(c, intervals=(first, replace(last, end=last.end + timedelta(seconds=1)))),
        ):
            with self.assertRaises(ValueError):
                replace(self.p, scenarios=(replace(dry, case=case), *others))
        for sell in ((30,), (30, 100), (51, 80), (True, 80), (float("-inf"), 80)):
            with self.assertRaises(ValueError):
                replace(self.p, sell=sell)
        with self.assertRaises(ValueError):
            replace(self.p, buy=(100, 100))

    def test_reordering_scenarios_preserves_the_comparison(self):
        reordered = experiment(replace(self.p, scenarios=self.p.scenarios[::-1]))
        for name in ("mean", "optimal", "perfect"):
            a, b = getattr(self.result, name), getattr(reordered, name)
            self.assertAlmostEqual(a.expected_nok, b.expected_nok)
            for before, after in zip(a.branches, reversed(b.branches), strict=True):
                self.assertEqual(before.name, after.name)
                self.assertAlmostEqual(before.net_nok, after.net_nok)
                self.assertEqual(before.commitment, after.commitment)

    def test_identical_paths_and_certain_inflow_have_no_information_value(self):
        copies = tuple(replace(s, case=self.p.base) for s in self.p.scenarios)
        for problem in (replace(self.p, scenarios=copies), example(100)):
            report = experiment(problem)
            self.assertAlmostEqual(report.optimal.expected_nok, 100)
            self.assertAlmostEqual(report.evpi, 0)
            self.assertAlmostEqual(report.vss, 0)

    def test_signed_prices_and_mixed_duration_with_power_cap(self):
        p = example(100)
        first, last = p.base.intervals
        split = first.start + timedelta(minutes=15)
        # Force 0.5 MWh into a negative-price quarter and 1.75 into the rest.
        # There is no bypass. Only the 2 MW generator rating limits release.
        plant = replace(p.base.plant, max_flow_m3s=5, max_spill_m3s=0)
        slots = (
            replace(first, end=split, price_per_mwh=-20, inflow_m3s=2),
            replace(last, start=split, end=split + timedelta(minutes=52.5), inflow_m3s=2),
        )
        path = replace(p.scenarios[0], case=replace(p.base, plant=plant, intervals=slots))
        result = experiment(replace(p, scenarios=(path,), sell=(-40, 80), buy=(-10, 180)))
        self.assertAlmostEqual(result.optimal.expected_nok, 165)
        self.assertEqual(result.optimal.branches[0].commitment, (0.5, 1.75))

    def test_no_unmodelled_overflow_or_unverified_solution(self):
        plant = replace(self.p.base.plant, max_spill_m3s=0)
        paths = tuple(replace(s, case=replace(s.case, plant=plant)) for s in self.p.scenarios)
        with self.assertRaisesRegex(VerificationError, "no optimal"):
            experiment(replace(self.p, scenarios=paths))
        with patch("hydropower.inflow.linprog") as solve:
            solve.return_value.success = False
            with self.assertRaisesRegex(VerificationError, "no optimal"):
                experiment(self.p)

    def test_wrong_information_set_or_suboptimal_common_contract(self):
        with self.assertRaisesRegex(VerificationError, "changed after observing"):
            verify_policy(self.p, self.result.perfect)
        with self.assertRaisesRegex(VerificationError, "optimality bound"):
            verify_policy(self.p, self.result.mean)
        with self.assertRaisesRegex(VerificationError, "changed after observing"):
            verify_policy(self.p, self.result.optimal, fixed=(0.5, 2))

    def test_bad_evidence_never_reaches_ledger(self):
        best = self.result.optimal
        dry, normal, wet = best.branches
        first, last = dry.schedule.steps
        wrong = replace(dry.schedule, steps=(replace(first, end_storage_m3=1), last))
        corrupt = (
            replace(dry, net_nok=101),
            replace(dry, commitment=(0, 3)),
            replace(dry, shortfall=(1, 0), surplus=(1, 0)),
            replace(dry, delivery_value=(101, 110)),
            replace(dry, water_value=(float("nan"), 0)),
            replace(dry, schedule=wrong),
            replace(dry, surplus=()),
        )
        for bad in corrupt:
            policy = replace(best, branches=(bad, normal, wet))
            with self.assertRaises(VerificationError):
                next(ledger(self.p, replace(self.result, optimal=policy)))
        for policy in (replace(best, expected_nok=176), replace(best, branches=(dry,))):
            with self.assertRaises(VerificationError):
                verify_policy(self.p, policy)
