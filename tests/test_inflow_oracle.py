"""Exact continuous benchmark for the synthetic two-hour inflow experiment."""

import unittest
from fractions import Fraction

from hydropower.inflow import example, experiment, lab_plans


def _recourse(x, y):
    """Best net NOK in each branch for any real contract (x,y) in [0,2]²."""

    # With R = 1 or 2 MWh, every split of R is feasible. From zero generation,
    # first avoid buying hour 2 shortfalls (180), then hour 1 shortfalls (100).
    # Sell the remainder in hour 2. It fits there and earns 80 vs 30 in hour 1.
    def scarce(r):
        return 80 * r - 50 * x - 80 * y + 80 * min(r, y) + 20 * min(r, x + y)

    # Wet must enter hour 2 empty. Even generation 2 and bypass 1 leave 1 MWh
    # after the inflow of 4. Positive sale prices force generation of 2 in both hours.
    return scarce(1), scarce(2), 220 + 20 * (x + y)


def _expectation(dry, values):
    d, n, w = values
    return dry * d + (1 - dry) * (2 * n + w) / 3


class InflowOracleTests(unittest.TestCase):
    def test_all_dry_probabilities_against_continuous_optimum(self):
        rows = lab_plans()
        self.assertEqual(len(rows), 101)
        for percent, row in enumerate(rows):
            with self.subTest(dry_percent=percent):
                dry = Fraction(percent, 100)
                # For fixed generation, sell < contract < buy makes q = g optimal.
                # With mean inflow the whole 3 - 2d MWh budget can be used by
                # filling the dearer second hour first. Reprice in actual branches.
                volume = 3 - 2 * dry
                mean = max(0, volume - 2), min(2, volume)
                for q, target in zip(row["mean"], mean, strict=True):
                    self.assertAlmostEqual(q, float(target))
                mean_net = _expectation(dry, _recourse(*mean))
                self.assertAlmostEqual(row["mean_nok"], float(mean_net))

                # From _recourse, the slope in x is at most -30 in Dry and
                # Normal and +20 in Wet. P(Wet) <= 1/3, so x = 0 uniquely.
                # Then the slope in y is +20 up to 1 and 20 - 100d above 1.
                # This bounds the whole continuous square, including the tie face.
                x, y = row["optimal"]
                self.assertAlmostEqual(x, 0)
                if percent == 20:
                    self.assertTrue(1 <= y <= 2)
                else:
                    self.assertAlmostEqual(y, 2 if percent < 20 else 1)
                best = max(200 - 100 * dry, 220 - 200 * dry)
                perfect = _expectation(dry, (100, 200, 300))
                self.assertAlmostEqual(row["optimal_nok"], float(best))
                self.assertAlmostEqual(row["perfect_nok"], float(perfect))
                self.assertLessEqual(mean_net, best)
                self.assertLessEqual(best, perfect)

    def test_example_commitments_physical_paths_and_net_settlements(self):
        result = experiment(example())
        policies = (
            (result.mean, ((0.5, 2),) * 3, (-5, 175, 270)),
            (result.optimal, ((0, 1),) * 3, (100, 180, 240)),
            (result.perfect, ((0, 1), (0, 2), (2, 2)), (100, 200, 300)),
        )
        # Optimal recourse is unique here. Each row gives generation, bypass,
        # and the energy equivalent of stock at the two closing boundaries.
        paths = (
            ((0, 1), (0, 0), (1, 1)),
            ((0, 2), (0, 0), (2, 1)),
            ((2, 2), (0, 1), (0, 1)),
        )
        for policy, commitments, net in policies:
            for branch, q, value, path in zip(
                policy.branches, commitments, net, paths, strict=True
            ):
                for planned, expected in zip(branch.commitment, q, strict=True):
                    self.assertAlmostEqual(planned, expected)
                self.assertAlmostEqual(branch.net_nok, value)
                for step, g, b, s in zip(branch.schedule.steps, *path, strict=True):
                    self.assertAlmostEqual(step.energy_mwh, g)
                    self.assertAlmostEqual(step.spill_m3s, b)
                    self.assertAlmostEqual(step.end_storage_m3, 3600 * s)
