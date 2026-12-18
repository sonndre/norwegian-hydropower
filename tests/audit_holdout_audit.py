"""Independently audit the six-month holdout from the local NO5 source files."""

import json
import unittest
from datetime import UTC, date, datetime, time, timedelta, timezone
from decimal import Decimal
from functools import lru_cache

from hydropower.holdout import holdout
from hydropower.model import Plant
from hydropower.prices import HOLDOUT_DIR, load_holdout
from tests import audit_historical_audit as february

HOUR = timedelta(hours=1)
WEEK = timedelta(days=7)
CEST = timezone(2 * HOUR)
DATES = tuple(date(2025, 4, 1) + timedelta(days=i) for i in range(183))
# The February audit proves this frozen profile optimal for 25–31 January.
JANUARY = (8, 0, 0, 0, 0, 0, 4, 10, 10, 10, 10, 0, 0, 0, 4, 0, 10, 10, 10, 10, 0, 0, 0, 0)


@lru_cache(maxsize=16)
def _raw(day):
    """Index one day by its Oslo clock hour. Check the spring transition explicitly."""
    rows = json.loads((HOLDOUT_DIR / f"{day}_NO5.json").read_bytes(), parse_float=Decimal)
    jump = (date(2025, 3, 30), 2)
    hours = [h for h in range(24) if (day, h) != jump]
    slots = {}
    for h, row in zip(hours, rows, strict=True):
        zone = timezone(HOUR) if (day, h) < jump else CEST
        start = datetime.combine(day, time(h), zone)
        end = datetime.fromisoformat(row["time_end"])
        if datetime.fromisoformat(row["time_start"]) != start or end != start + HOUR:
            raise ValueError(f"Unexpected NO5 source interval at {start}")
        ore = row["NOK_per_kWh"] * 100_000  # Integer øre/MWh preserves exact ties.
        if ore != int(ore):
            raise ValueError(f"Unexpected price precision at {start}")
        slots[h] = start.astimezone(UTC), int(ore)
    return slots


def _inputs(day):
    lagged = _raw(day - WEEK).copy()
    if day == date(2025, 4, 6):
        lagged[2] = _raw(day - 2 * WEEK)[2]
    starts, weekly = zip(*(lagged[h] for h in range(24)), strict=True)
    actual = tuple(price for _, price in _raw(day).values())
    return starts, weekly, actual


class HoldoutAuditTests(unittest.TestCase):
    def test_frozen_profiles_and_exact_daily_bounds(self):
        days = holdout(load_holdout())
        self.assertEqual(tuple(d.day for d in days), DATES)
        plant = Plant(32 * 3600, 16 * 3600, 16 * 3600, 10, 1 / 3600, max_power_mw=10)
        ambiguous_days = total_low = total_high = 0
        for d in days:
            with self.subTest(day=d.day):
                sources, weekly, actual = _inputs(d.day)
                midnight = datetime.combine(d.day, time.min, CEST)
                self.assertEqual(d.cutoff, midnight - timedelta(hours=12, minutes=15))
                self.assertEqual(d.source_starts, sources)
                for case, prices in ((d.forecast, weekly), (d.actual, actual)):
                    self.assertEqual(case.plant, plant)
                    for h, (slot, price) in enumerate(zip(case.intervals, prices, strict=True)):
                        start = midnight + h * HOUR
                        self.assertEqual((slot.start, slot.end), (start, start + HOUR))
                        self.assertEqual(slot.inflow_m3s, 4)
                        self.assertAlmostEqual(slot.price_per_mwh, price / 100)

                flat, january, chosen, hindsight = d.outcomes
                self.assertEqual(tuple(s.power_mw for s in flat.schedule.steps), (4,) * 24)
                self.assertEqual(tuple(s.power_mw for s in january.schedule.steps), JANUARY)
                settlement = [price / 100 for price in actual]
                for outcome in d.outcomes:
                    february.HistoricalAuditTests._replay(self, outcome, settlement, midnight)

                best, low, high = february._optimum(weekly, actual)
                planned = sum(
                    price * step.power_mw
                    for price, step in zip(weekly, chosen.schedule.steps, strict=True)
                )
                self.assertAlmostEqual(planned / 100, best / 100, delta=1e-6)
                self.assertLessEqual(low / 100 - 1e-6, chosen.cash)
                self.assertLessEqual(chosen.cash, high / 100 + 1e-6)
                ambiguous_days += low != high
                total_low += low
                total_high += high
                upper = february._optimum(actual, actual)[0] / 100
                self.assertAlmostEqual(hindsight.cash, upper, delta=1e-6)

        # Equal daily endpoints let us sum independent bounds. Both are post-hoc diagnostics.
        self.assertEqual(ambiguous_days, 26)
        self.assertEqual((total_low, total_high), (785_735_352, 786_610_780))  # øre
