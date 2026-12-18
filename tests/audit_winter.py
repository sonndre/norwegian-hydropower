"""Guard the winter information boundary and the frozen summer comparison."""

import json
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from hydropower.winter import evaluate, opening
from hydropower.winter.diagnostics import analyze, crps
from tests.audit_winter_scores import ROOT, read


class WinterInputs(unittest.TestCase):
    def test_history_correction_invalidates_opening(self):
        warm, changes, stamps = opening.local_profiles(
            opening.DATA / "history", opening.PRIOR, opening.WARM
        )
        self.assertFalse(changes)
        with (
            patch.object(opening, "local_profiles", return_value=(warm, ["2024-12-15"], stamps)),
            self.assertRaisesRegex(ValueError, "ordinary days in history"),
        ):
            opening.prepare()

    def test_reconstruct_opening_from_history_before_delivery_is_read(self):
        warm, record, latest = opening.prepare()
        self.assertEqual(tuple(p.day for p in warm), opening.PRIOR)
        self.assertEqual(record["latest_price"], "2024-12-15")
        record["mw"]["scenario"][0] += 1
        with (
            patch.object(evaluate, "prepare", return_value=(warm, record, latest)),
            patch.object(evaluate, "local_profiles") as delivery,
            self.assertRaisesRegex(ValueError, "opening differs"),
        ):
            evaluate.sources()
        delivery.assert_not_called()

    def test_receipt_time_must_strictly_separate_both_archives(self):
        warm, record, previous = opening.prepare()
        issued = datetime.fromisoformat(json.loads(opening.RECEIPT.read_bytes())["saved_utc"])
        prices, changes, stamps = evaluate.local_profiles(
            opening.DATA / "day-ahead", opening.DAYS, evaluate.PRICES
        )
        # Even an out-of-order capture in the middle of the archive must count.
        for before, after in ((issued, stamps), (previous, [stamps[0], issued, *stamps[2:]])):
            with (
                self.subTest(before=before),
                patch.object(evaluate, "prepare", return_value=(warm, record, before)),
                patch.object(evaluate, "local_profiles", return_value=(prices, changes, after)),
                self.assertRaisesRegex(ValueError, "retrieval sequence"),
            ):
                evaluate.sources()

    def test_summer_manifest_and_ledger_are_both_pinned(self):
        original = Path.read_bytes
        for name in ("run.json", "hourly.csv"):
            path = (ROOT.parent / "results" if name == "run.json" else ROOT) / "water" / name

            def altered(file, target=path):
                # Valid JSON/CSV, different bytes. Never write to either archive.
                return original(file) + (b"\n" if file == target else b"")

            with (
                self.subTest(name=name),
                patch.object(Path, "read_bytes", altered),
                self.assertRaisesRegex(ValueError, "SHA-256"),
            ):
                evaluate.reference()


class WinterDiagnostics(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = {
            name: read(ROOT / "winter", name)
            for name in ("hourly.csv", "scenarios.csv", "daily.csv", "curves.csv", "totals.csv")
        }

    def test_score_uses_next_issue_even_when_delivery_prices_are_unavailable(self):
        def score():
            return analyze("winter", self.records, opening.DAYS)[0]

        original = score()
        hours = [dict(r) for r in self.records["hourly.csv"]]
        for row in hours:
            del row["actual_ticks"]
        with patch.dict(self.records, {"hourly.csv": hours}):
            self.assertEqual(score(), original)
            # A one-tick revision to one hour on day two can change only day one's score.
            hours[24]["forecast_ticks"] = int(hours[24]["forecast_ticks"]) + 1
            revised = score()
        self.assertEqual(abs(revised[0]["point_ticks"] - original[0]["point_ticks"]), 1)
        self.assertEqual(revised[1:], original[1:])

    def test_reject_shifted_inputs_and_unequal_energy(self):
        quote = int(self.records["scenarios.csv"][0]["quote_x14"])
        cases = (
            ("scenarios.csv", 0, "hour", 1, "shifted revision hour"),
            ("scenarios.csv", 0, "quote_x14", quote + 1, "scenario mean"),
            ("curves.csv", 1, "stock_mwh", 0, "stock grid"),
            ("hourly.csv", -1, "tail_ticks", 0, "update calendar"),
            ("totals.csv", -1, "mwh", 9407, "water budgets"),
        )
        for name, index, key, value, message in cases:
            with (
                self.subTest(field=key),
                patch.dict(self.records[name][index], {key: value}),
                self.assertRaisesRegex(ValueError, message),
            ):
                analyze("winter", self.records, opening.DAYS)

    def test_crps_requires_all_members_and_exact_ticks(self):
        for members, observation in (([0] * 13, 0), ([0] * 13 + [0.5], 0), ([0] * 14, True)):
            with self.assertRaises(ValueError):
                crps(members, observation)
