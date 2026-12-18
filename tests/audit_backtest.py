"""Source integrity, decision timing and reproduction of the public historical outputs."""

import csv
import json
import sys
import unittest
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from hydropower.__main__ import main
from hydropower.backtest import backtest, weekly_forecast
from hydropower.history_report import run_history
from hydropower.prices import DATA_DIR, DATES, DELIVERY, grid, load_prices, parse_day


class PriceTests(unittest.TestCase):
    def setUp(self):
        self.day = DELIVERY[0]
        self.rows = json.loads((DATA_DIR / f"{self.day}_NO5.json").read_bytes())

    def parse(self, rows):
        return parse_day(self.day, json.dumps(rows).encode())

    def test_frozen_snapshot_and_units(self):
        manifest = (DATA_DIR / "manifest.json").read_bytes()
        self.assertEqual(
            sha256(manifest).hexdigest(),
            "3fac40e02f7706938a4dfd5260f6cfa6d0dea66b3c2c98266fd9de1588f2deeb",
        )
        prices = load_prices()
        self.assertEqual(sum(map(len, prices.values())), 840)
        self.assertEqual(sum(len(prices[d]) for d in DELIVERY), 672)
        first = prices[self.day][0]
        self.assertEqual(first.start.isoformat(), "2025-01-31T23:00:00+00:00")
        self.assertEqual(first.price_per_mwh, 459.17)
        self.assertEqual(self.parse(self.rows[::-1]), prices[self.day])
        for day in DATES:
            rows = json.loads((DATA_DIR / f"{day}_NO5.json").read_bytes(), parse_float=Decimal)
            for row in rows:
                difference = row["NOK_per_kWh"] - row["EUR_per_kWh"] * row["EXR"]
                self.assertLessEqual(abs(difference), Decimal("0.000005"))

    def test_bad_rows_fail_and_negative_prices_survive(self):
        for field, value in (
            ("NOK_per_kWh", None),
            ("NOK_per_kWh", True),
            ("NOK_per_kWh", "0.5"),
            ("NOK_per_kWh", float("nan")),
            ("time_start", "2025-02-01T00:00:00"),
            ("time_end", "2025-02-01T00:15:00+01:00"),
            ("time_start", "2025-02-01T00:00:00+02:00"),
        ):
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                self.parse([{**self.rows[0], field: value}, *self.rows[1:]])
        for rows in (self.rows[1:], [self.rows[1], *self.rows[1:]]):
            with self.assertRaises(ValueError):
                self.parse(rows)
        self.rows[0]["NOK_per_kWh"] = -0.057
        self.assertEqual(self.parse(self.rows)[0].price_per_mwh, -57)
        for day in (date(2025, 3, 30), date(2025, 10, 26)):
            with self.assertRaisesRegex(ValueError, "24-hour"):
                grid(day)

    def test_altered_snapshot_prevents_reporting(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "manifest.json").write_bytes((DATA_DIR / "manifest.json").read_bytes())
            (folder / f"{DATES[0]}_NO5.json").write_bytes(b"[]")
            with (
                patch(
                    "hydropower.history_report.load_prices", side_effect=lambda: load_prices(folder)
                ),
                self.assertRaisesRegex(ValueError, "SHA-256"),
            ):
                run_history(folder / "report")
            self.assertFalse((folder / "report").exists())


class HistoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prices = load_prices()
        cls.base = backtest(cls.prices)

    def test_weekly_cannot_read_target_prices_and_uses_them_a_week_later(self):
        pivot = 8
        day = DELIVERY[pivot]
        changed = dict(self.prices)
        changed[day] = tuple(replace(p, price_per_mwh=-p.price_per_mwh) for p in changed[day])
        rerun = backtest(changed)
        for i, (before, after) in enumerate(zip(self.base, rerun, strict=True)):
            if i == pivot + 7:
                self.assertNotEqual(before.forecast, after.forecast)
                self.assertEqual(
                    [p.price_per_mwh for p in after.forecast.intervals],
                    [p.price_per_mwh for p in changed[day]],
                )
            else:
                self.assertEqual(before.forecast, after.forecast)
                for original, new in zip(before.outcomes[:2], after.outcomes[:2], strict=True):
                    self.assertEqual(
                        [s.power_mw for s in original.schedule.steps],
                        [s.power_mw for s in new.schedule.steps],
                    )
        self.assertAlmostEqual(self.base[pivot].gain_nok, -rerun[pivot].gain_nok)
        self.assertGreater(self.base[pivot].gain_nok, 0)

    def test_guard_against_wrong_source_day_and_missing_history(self):
        with self.assertRaisesRegex(ValueError, "calendar"):
            weekly_forecast(DELIVERY[0], self.prices[DELIVERY[0]], self.base[0].actual.plant)
        with self.assertRaisesRegex(ValueError, "exactly"):
            backtest({d: self.prices[d] for d in DELIVERY})

    def test_smallest_gain_feasible_rescheduling_example(self):
        d = min(self.base, key=lambda item: item.gain_nok)
        self.assertEqual(d.day, date(2025, 2, 24))
        self.assertAlmostEqual(d.gain_nok, 664.56)
        slots = d.actual.intervals
        plan = d.outcomes[1].schedule.steps
        self.assertEqual((plan[3].power_mw, plan[17].power_mw), (10, 0))
        # Moving 4 MWh from 03:00 to 17:00 holds it at boundaries 04:00–17:00.
        self.assertAlmostEqual(max(s.end_storage_m3 / 3600 for s in plan[3:17]), 28)
        self.assertAlmostEqual(4 * (slots[17].price_per_mwh - slots[3].price_per_mwh), 919.16)
        stock = 16
        for i, step in enumerate(plan):
            mw = step.power_mw + {3: -4, 17: 4}.get(i, 0)
            self.assertTrue(0 <= mw <= 10)
            stock += 4 - mw
            self.assertTrue(0 <= stock <= 32)
        self.assertEqual(stock, 16)

    def test_cli_ledger_aggregates_and_storage(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            with (
                patch.object(sys, "argv", ["hydropower", "backtest", "--output", tmp]),
                patch("builtins.print"),
            ):
                main()

            def read(name):
                with (folder / name).open(encoding="utf-8", newline="") as file:
                    return list(csv.DictReader(file))

            daily = read("daily.csv")
            hourly = read("hourly.csv")
            storage = read("storage.csv")
            self.assertEqual((len(daily), len(hourly), len(storage)), (28, 672, 3))
            for i, row in enumerate(daily):
                slots = hourly[24 * i : 24 * (i + 1)]
                self.assertEqual(row["date_oslo"], str(DELIVERY[i]))
                self.assertEqual(row["forecast_source_date"], str(DELIVERY[i] - timedelta(days=7)))
                for name in ("flat", "weekly", "hindsight"):
                    cash = sum(Decimal(s[name + "_nok"]) for s in slots)
                    self.assertEqual(cash, Decimal(row[name + "_nok"]))
                    self.assertEqual(sum(Decimal(s[name + "_mwh"]) for s in slots), 96)
                    self.assertEqual(Decimal(slots[0][name + "_open_mwh"]), 16)
                    self.assertEqual(Decimal(slots[-1][name + "_close_mwh"]), 16)
                    self.assertLessEqual(float(row[name + "_max_stock_error_m3"]), 1e-6)
            self.assertEqual([int(r["capacity_mwh"]) for r in storage], [16, 32, 64])
            for name in ("flat_nok", "weekly_nok", "hindsight_nok"):
                self.assertEqual(
                    sum(Decimal(row[name]) for row in daily), Decimal(storage[1][name])
                )
            self.assertEqual(len({r["flat_nok"] for r in storage}), 1)
            self.assertEqual(storage[1]["flat_nok"], "2275092.44")
            self.assertEqual(storage[1]["hindsight_nok"], "2751528.88")
            self.assertEqual(json.loads((folder / "run.json").read_text())["scored_hours"], 672)
            report = (folder / "summary.md").read_text(encoding="utf-8")
            self.assertIn(f"{Decimal(storage[1]['weekly_vs_flat_nok']):+,.2f}", report)
            for name in ("month.png", "worst-day.png"):
                self.assertEqual((folder / name).read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
