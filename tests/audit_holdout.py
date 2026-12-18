"""Protect the frozen study, calendar fallback and figures reported to readers."""

import csv
import json
import unittest
from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from hydropower.backtest import weekly_inputs
from hydropower.holdout import PROTOCOL, holdout, read_protocol
from hydropower.holdout_report import MANIFEST_SHA256, audit, run_holdout
from hydropower.prices import DATA_DIR, HOLDOUT_DATES, HOLDOUT_DIR, OSLO, load_holdout
from hydropower.verify import VerificationError


class HoldoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prices = load_holdout()
        cls.days = holdout(cls.prices)

    def test_protocol_and_data_fingerprints(self):
        spec = read_protocol()
        self.assertEqual(
            sha256((DATA_DIR / "manifest.json").read_bytes()).hexdigest(),
            spec["january_source_manifest_sha256"],
        )
        self.assertEqual(
            sha256((HOLDOUT_DIR / "manifest.json").read_bytes()).hexdigest(), MANIFEST_SHA256
        )
        with TemporaryDirectory() as folder:
            changed = Path(folder) / "changed.json"
            changed.write_bytes(PROTOCOL.read_bytes().replace(b"11:45", b"13:45"))
            with self.assertRaisesRegex(VerificationError, "strategy file"):
                read_protocol(changed)
        self.assertEqual(len(self.prices), 191)
        self.assertEqual(sum(len(slots) for slots in self.prices.values()), 4583)
        for day in HOLDOUT_DATES:
            rows = json.loads((HOLDOUT_DIR / f"{day}_NO5.json").read_bytes(), parse_float=Decimal)
            for row in rows:
                error = row["NOK_per_kWh"] - row["EUR_per_kWh"] * row["EXR"]
                self.assertLessEqual(abs(error), Decimal("0.000005"))

    def test_fallback_is_only_for_the_clock_gap(self):
        spring = self.prices[date(2025, 3, 30)]
        fallback = self.prices[date(2025, 3, 23)]
        day = date(2025, 4, 6)
        matched = weekly_inputs(day, spring, fallback)
        self.assertEqual(matched[:2] + matched[3:], spring)
        self.assertEqual(matched[2], fallback[2])
        self.assertEqual(matched[2].start.astimezone(OSLO).hour, 2)
        for bad in (spring[:-1], (spring[0], *spring[:-1])):
            with self.assertRaises(ValueError):
                weekly_inputs(day, bad, fallback)
        with self.assertRaises(ValueError):
            weekly_inputs(day, spring)
        wrong = dict(self.prices)
        wrong.pop(date(2025, 6, 24))
        with self.assertRaises(ValueError):
            holdout(wrong)

    def test_unseen_prices_cannot_change_dispatch(self):
        prices = dict(self.prices)
        target = date(2025, 5, 8)
        prices[target] = tuple(replace(p, price_per_mwh=-p.price_per_mwh) for p in prices[target])
        changed = holdout(prices)
        for old, new in zip(self.days, changed, strict=True):
            if old.day == date(2025, 5, 15):
                self.assertNotEqual(old.forecast, new.forecast)
            else:
                self.assertEqual(old.forecast, new.forecast)
            for i in range(3):
                if i == 2 and old.day == date(2025, 5, 15):
                    continue
                before, after = old.outcomes[i], new.outcomes[i]
                self.assertEqual(
                    [s.power_mw for s in before.schedule.steps],
                    [s.power_mw for s in after.schedule.steps],
                )
                if old.day == target:
                    self.assertAlmostEqual(before.cash, -after.cash)

    def test_severe_miss_has_a_feasible_single_shift(self):
        day = min(self.days, key=lambda d: d.weekly.cash - d.outcomes[1].cash)
        self.assertEqual(day.day, date(2025, 5, 8))
        powers = [s.power_mw for s in day.weekly.schedule.steps]
        self.assertEqual((powers[1], powers[8]), (10, 0))
        powers[1], powers[8] = 0, 10
        stock = 16
        for mw in powers:
            stock += 4 - mw
            self.assertTrue(0 <= stock <= 32)
        self.assertEqual(stock, 16)
        cash = sum(mw * p.price_per_mwh for mw, p in zip(powers, day.actual.intervals, strict=True))
        self.assertAlmostEqual(cash - day.weekly.cash, 8272.90)

    def test_wrong_hindsight_bound_prevents_publication(self):
        day = self.days[0]
        upper = day.outcomes[-1]
        bad = replace(upper, totals=replace(upper.totals, revenue=upper.cash + 100))
        corrupted = replace(day, outcomes=(*day.outcomes[:-1], bad))
        with self.assertRaisesRegex(VerificationError, "hindsight"):
            audit(corrupted)
        with (
            TemporaryDirectory() as tmp,
            patch("hydropower.holdout_report.holdout", return_value=(corrupted,)),
        ):
            path = Path(tmp) / "run"
            with self.assertRaisesRegex(VerificationError, "hindsight"):
                run_holdout(path)
            self.assertFalse(path.exists())

    def test_exported_ledger_and_monthly_cash(self):
        root = PROTOCOL.parents[1] / "build" / "no5-2025-04-09"

        def read(name):
            with (root / name).open(encoding="utf-8", newline="") as f:
                return list(csv.DictReader(f))

        slots, days, months = read("hourly.csv"), read("daily.csv"), read("monthly.csv")
        self.assertEqual((len(slots), len(days), len(months)), (4392, 183, 6))
        self.assertEqual(sum(Decimal(s["actual_nok_mwh"]) < 0 for s in slots), 34)
        self.assertEqual(sum(Decimal(s["actual_nok_mwh"]) == 0 for s in slots), 1)
        for i, d in enumerate(self.days):
            subset = slots[24 * i : 24 * (i + 1)]
            for h, s in enumerate(subset):
                self.assertEqual(datetime.fromisoformat(s["source_start_utc"]), d.source_starts[h])
                self.assertEqual(
                    Decimal(s["actual_nok_mwh"]), Decimal(str(d.actual.intervals[h].price_per_mwh))
                )
                self.assertEqual(
                    Decimal(s["forecast_nok_mwh"]),
                    Decimal(str(d.forecast.intervals[h].price_per_mwh)),
                )
            for name in ("flat", "january", "weekly", "hindsight"):
                for s in subset:
                    self.assertEqual(
                        Decimal(s[name + "_mwh"]) * Decimal(s["actual_nok_mwh"]),
                        Decimal(s[name + "_nok"]),
                    )
                self.assertEqual(sum(Decimal(s[name + "_mwh"]) for s in subset), 96)
                self.assertEqual(
                    sum(Decimal(s[name + "_nok"]) for s in subset), Decimal(days[i][name + "_nok"])
                )
        for m in months:
            group = [d for d in days if d["date_oslo"].startswith(m["month_oslo"])]
            self.assertEqual(len(group), int(m["days"]))
            for key in (
                "flat_nok",
                "january_nok",
                "weekly_nok",
                "hindsight_nok",
                "weekly_vs_january_nok",
            ):
                self.assertEqual(sum(Decimal(d[key]) for d in group), Decimal(m[key]))
        self.assertEqual(
            sum(Decimal(m["weekly_vs_january_nok"]) for m in months), Decimal("132835.22")
        )
        self.assertEqual(months[4]["min_weekly_vs_january_nok"], "-563.92")
        self.assertEqual(months[4]["max_weekly_vs_january_nok"], "788.96")
