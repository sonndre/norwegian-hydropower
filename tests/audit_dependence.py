"""Reject invalid receipts, marginal forecasts and matched water budgets."""

import json
import unittest
from datetime import datetime
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

from hydropower.dependence import evaluate, model, opening
from hydropower.forecast import Profile
from hydropower.water.model import Outlook


class DependenceOpening(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prepared = opening.prepare()
        cls.issue = datetime.fromisoformat(json.loads(opening.RECEIPT.read_bytes())["saved_utc"])

    def test_receipt_bytes_are_pinned(self):
        receipt = json.loads(opening.RECEIPT.read_bytes())
        receipt["shuffled_mw"][0] += 1
        with (
            patch.object(evaluate, "prepare", return_value=self.prepared),
            patch.object(Path, "read_bytes", return_value=json.dumps(receipt).encode()),
            patch.object(evaluate, "local_profiles") as delivery,
            self.assertRaisesRegex(ValueError, "SHA-256"),
        ):
            evaluate.sources()
        delivery.assert_not_called()

    def test_invalid_opening_stops_before_delivery_access(self):
        history, record, previous = self.prepared
        changed = {**record, "shuffled_mw": record["shuffled_mw"].copy()}
        changed["shuffled_mw"][0] += 1
        for reason, plan, last in (
            ("opening decisions changed", changed, previous),
            ("history must precede", record, self.issue),
        ):
            with (
                self.subTest(reason=reason),
                patch.object(evaluate, "prepare", return_value=(history, plan, last)),
                patch.object(
                    evaluate, "local_profiles", side_effect=AssertionError("early access")
                ),
                self.assertRaisesRegex(ValueError, reason),
            ):
                evaluate.sources()

    def test_even_one_early_delivery_capture_invalidates_archive(self):
        prices, changes, stamps = evaluate.local_profiles(
            opening.DATA / "day-ahead", opening.DAYS, evaluate.PRICES
        )
        stamps[-1] = self.issue
        with (
            patch.object(evaluate, "prepare", return_value=self.prepared),
            patch.object(evaluate, "local_profiles", return_value=(prices, changes, stamps)),
            self.assertRaisesRegex(ValueError, "chronology"),
        ):
            evaluate.sources()


class DependenceScores(unittest.TestCase):
    def setUp(self):
        self.ticks = 20_000_000
        q = 14 * self.ticks
        paths = ((q,) * 24, (-q,) * 24) * 7
        today, tomorrow = (Profile(day, 1, (0,) * 24) for day in opening.DAYS[:2])
        self.f = Outlook(today, Fraction(1, 2), tomorrow, paths)

    def test_one_reversed_hour_changes_only_the_joint_score(self):
        # Reversing a single hour leaves all 24 marginal distributions unchanged.
        # Each of its 23 pairs has the same 4000 NOK/MWh forecast spread error.
        reversed_hour = tuple((-p[0], *p[1:]) for p in self.f.quotes)
        result = model.scores(self.f, reversed_hour, self.f.tomorrow)
        pair = (196 * 2 * self.ticks) ** 2
        self.assertGreater(pair, 2**63)
        self.assertEqual(result["crps_x2744"], 24 * 2744 * self.ticks // 2)
        self.assertEqual(result["scenario_vs"], 0)
        self.assertEqual(result["shuffled_vs"], 23 * pair)

    def test_preserving_just_the_hourly_mean_is_insufficient(self):
        # Replace a positive and a negative quote with two zeros at hour zero.
        paths = list(self.f.quotes)
        for j in (0, 1):
            paths[j] = (0, *paths[j][1:])
        with self.assertRaisesRegex(ArithmeticError, "distribution changed"):
            model.scores(self.f, paths, self.f.tomorrow)

    def test_reject_malformed_grids_and_wrong_forecast_day(self):
        paths = self.f.quotes
        for bad in (paths[:-1], (*paths[:-1], paths[-1][:-1])):
            with self.assertRaises(ValueError):
                model.shuffled(self.f.today.day, bad)
            with self.assertRaises(ValueError):
                model.variogram(bad, self.f.tomorrow.ticks)
        with self.assertRaises(ValueError):
            model.variogram(paths, (0.0,) * 24)
        with self.assertRaisesRegex(ValueError, "forecast target"):
            model.scores(self.f, paths, self.f.today)


class MatchedPeriods(unittest.TestCase):
    def test_reject_physical_mismatches_even_when_cash_agrees(self):
        days = opening.DAYS[:2]

        def path(midnight, final=16):
            return [
                {
                    "day": str(day),
                    "opening_mwh": a,
                    "closing_mwh": b,
                    "mwh": 96 + a - b,
                    "cash_ticks": 0,
                }
                for day, a, b in zip(days, (16, midnight), (midnight, final), strict=True)
            ]

        left, right = path(12), path(20)
        with patch.object(evaluate, "DAYS", days):
            (interval,) = evaluate.periods(left, right)
            self.assertEqual((interval["days"], interval["mwh_each"]), (2, 192))
            with patch.dict(right[1], opening_mwh=19), self.assertRaises(ValueError):
                evaluate.periods(left, right)
            with patch.dict(right[0], mwh=93), self.assertRaisesRegex(ArithmeticError, "balance"):
                evaluate.periods(left, right)
            with self.assertRaisesRegex(ArithmeticError, "balance"):
                evaluate.periods(path(33), right)
            with self.assertRaisesRegex(ArithmeticError, "final budgets"):
                evaluate.periods(path(12, 15), path(20, 15))
