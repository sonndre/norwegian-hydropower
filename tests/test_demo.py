"""Exercise the public CLI, including the files a reviewer will see."""

import csv
import os
import subprocess
import sys
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from hydropower.demo import four_hours, run_demo, summary
from hydropower.experiment import compare, evaluate, flat
from hydropower.model import Result, Status
from hydropower.solver import solve
from hydropower.verify import VerificationError
from tests.fixtures import immediate, two_hours


class DemoTests(unittest.TestCase):
    def test_offline_cli_matches_hand_values_and_published_ledger(self):
        with TemporaryDirectory() as tmp:
            target = Path(tmp)
            run = subprocess.run(
                [sys.executable, "-m", "hydropower", "--output", tmp],
                check=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
                env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            )
            self.assertIn("9.1%", run.stdout)
            with (target / "dispatch.csv").open(encoding="utf-8", newline="") as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), 12)
            for name, mw, stocks, cash in (
                ("Flat", [0.5] * 4, [1] * 4, 85),
                ("Forecast", [0, 1, 1, 0], [1.5, 1, 0.5, 1], 90),
                ("Hindsight", [0, 1, 0, 1], [1.5, 1, 1.5, 1], 140),
            ):
                entries = [r for r in rows if r["policy"] == name]
                self.assertEqual([float(r["power_mw"]) for r in entries], mw)
                self.assertEqual([float(r["end_storage_mwh"]) for r in entries], stocks)
                self.assertAlmostEqual(sum(float(r["realized_nok"]) for r in entries), cash)
            self.assertEqual((target / "comparison.png").read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
            for filename in ("summary.md", "dispatch.csv"):
                published = Path(__file__).resolve().parents[1] / "demo" / filename
                self.assertEqual(
                    (target / filename).read_text(encoding="utf-8"),
                    published.read_text(encoding="utf-8"),
                )

    def test_invalid_optimum_cannot_create_report_files(self):
        schedule = solve(four_hours()[0]).schedule
        bad = replace(schedule, objective=9999)
        with TemporaryDirectory() as tmp:
            with (
                patch("hydropower.experiment.solve", return_value=Result(Status.OPTIMAL, bad, "")),
                self.assertRaisesRegex(VerificationError, "objective"),
            ):
                run_demo(Path(tmp))
            self.assertFalse(list(Path(tmp).iterdir()))

    def test_unseen_prices_can_make_a_frozen_plan_lose(self):
        forecast, actual = four_hours()
        other = replace(
            actual,
            intervals=tuple(
                replace(t, price_per_mwh=p)
                for t, p in zip(actual.intervals, [500, 1, 2, 500], strict=True)
            ),
        )
        _, original, _ = evaluate(forecast, actual)
        flat, changed, upper = evaluate(forecast, other)
        self.assertEqual(
            [s.flow_m3s for s in original.schedule.steps],
            [s.flow_m3s for s in changed.schedule.steps],
        )
        self.assertEqual(changed.cash, 3)
        self.assertEqual(flat.cash, 501.5)
        self.assertEqual(upper.cash, 1000)
        self.assertIn("-100.0%", summary(other, (flat, changed, upper)))

    def test_tied_rules_and_zero_opportunity(self):
        forecast, actual = four_hours()
        equal = replace(
            actual, intervals=tuple(replace(t, price_per_mwh=20) for t in actual.intervals)
        )
        outcomes = evaluate(forecast, equal)
        self.assertEqual([p.cash for p in outcomes], [40, 40, 40])
        self.assertIn("undefined", summary(equal, outcomes))
        outcomes = evaluate(actual, actual)
        self.assertAlmostEqual(outcomes[1].cash, outcomes[2].cash)

    def test_inferior_hindsight_and_invalid_flat_policy_are_rejected(self):
        forecast, actual = four_hours()
        false_upper = Result(Status.OPTIMAL, flat(actual), "")
        with (
            patch("hydropower.experiment.solve", side_effect=[solve(forecast), false_upper]),
            self.assertRaisesRegex(VerificationError, "earns less"),
        ):
            evaluate(forecast, actual)
        with self.assertRaisesRegex(ValueError, "steady inflow"):
            flat(two_hours())
        with self.assertRaisesRegex(VerificationError, "turbine volume"):
            flat(replace(actual, plant=replace(actual.plant, max_flow_m3s=0.4)))

    def test_invalid_baseline_and_mismatched_water_are_rejected(self):
        case = two_hours()
        result = solve(case)
        early = immediate(case)
        with self.assertRaisesRegex(VerificationError, "objective"):
            compare(case, replace(early, objective=-1), result)
        free = replace(case, plant=replace(case.plant, terminal_m3=None))
        half = replace(case, plant=replace(case.plant, terminal_m3=1800))
        with self.assertRaisesRegex(VerificationError, "unequal final"):
            compare(free, immediate(half), solve(free))
        with self.assertRaisesRegex(VerificationError, "earns less"):
            compare(case, result.schedule, replace(result, schedule=early))
