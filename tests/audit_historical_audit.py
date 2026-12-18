"""Rebuild the February experiment from source prices without using the LP to score it."""

import json
import unittest
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

from hydropower.backtest import backtest
from hydropower.bounds import optimum as _optimum
from hydropower.prices import DATA_DIR, load_prices

HOUR = timedelta(hours=1)
CET = timezone(HOUR)  # The entire January–February fixture is on winter time.


def _prices(day):
    """Read the raw daily file independently, retaining exact decimal price ties."""
    path = DATA_DIR / f"{day}_NO5.json"
    rows = json.loads(path.read_text(encoding="utf-8"), parse_float=Decimal)
    midnight = datetime.combine(day, time(), CET)
    prices = []
    for hour, row in zip(range(24), rows, strict=True):
        start = midnight + hour * HOUR
        if (datetime.fromisoformat(row["time_start"]), datetime.fromisoformat(row["time_end"])) != (
            start,
            start + HOUR,
        ):
            raise ValueError(f"Unexpected raw interval at {start}")
        prices.append(row["NOK_per_kWh"] * 1000)
    return prices


class HistoricalAuditTests(unittest.TestCase):
    def test_exploratory_fixed_january_profile(self):
        # Chosen after inspecting February. Day-ahead prices through 31 Jan are
        # assumed published by 11:45 that day. No February inputs select the shape.
        january = [_prices(date(2025, 1, d)) for d in range(25, 32)]
        # Multiplying each hourly mean by seven avoids repeating decimals.
        shape = [sum(values) for values in zip(*january, strict=True)]
        fixed = [8, 0, 0, 0, 0, 0, 4, 10, 10, 10, 10, 0, 0, 0, 4, 0, 10, 10, 10, 10, 0, 0, 0, 0]
        stock = 16
        for mw in fixed:
            self.assertTrue(0 <= mw <= 10)
            stock += 4 - mw
            self.assertTrue(0 <= stock <= 32)
        self.assertEqual(stock, 16)
        self.assertEqual(sum(fixed), 96)
        planned = sum(p * mw for p, mw in zip(shape, fixed, strict=True))
        self.assertEqual(planned, _optimum(shape, shape)[0])
        cash = []
        for d in range(1, 29):
            actual = _prices(date(2025, 2, d))
            value = sum(p * mw for p, mw in zip(actual, fixed, strict=True))
            # The January optimum determines cash even if the DP finds ties.
            self.assertEqual(_optimum(shape, actual), (planned, value, value))
            cash.append(value)
        self.assertEqual(sum(cash), Decimal("2681370.72"))

    def test_tied_forecasts_can_settle_differently(self):
        # Eight MWh over two hours can all be sold in either hour.
        self.assertEqual(_optimum([1, 1], [1, 3]), (8, 8, 24))

    def test_all_days_against_source_and_independent_optima(self):
        days = backtest(load_prices())
        dates = [date(2025, 2, d) for d in range(1, 29)]
        self.assertEqual([d.day for d in days], dates)
        ambiguous = {}
        for day in days:
            with self.subTest(day=day.day):
                actual = _prices(day.day)
                weekly = _prices(day.day - timedelta(days=7))
                midnight = datetime.combine(day.day, time(), CET)
                self.assertEqual(day.cutoff, midnight - timedelta(hours=12, minutes=15))
                self.assertEqual(day.forecast.plant, day.actual.plant)
                plant = day.actual.plant
                self.assertEqual(plant.capacity_m3, 32 * 3600)
                self.assertEqual(plant.initial_m3, 16 * 3600)
                self.assertEqual(plant.terminal_m3, plant.initial_m3)
                self.assertEqual(plant.max_flow_m3s, 10)
                self.assertEqual(plant.max_power_mw, 10)
                self.assertEqual(plant.max_spill_m3s, 0)
                self.assertEqual(plant.mwh_per_m3, 1 / 3600)
                for case, prices in ((day.forecast, weekly), (day.actual, actual)):
                    for h, (slot, price) in enumerate(zip(case.intervals, prices, strict=True)):
                        self.assertEqual(
                            (slot.start, slot.end), (midnight + h * HOUR, midnight + (h + 1) * HOUR)
                        )
                        self.assertEqual(slot.inflow_m3s, 4)
                        self.assertAlmostEqual(slot.price_per_mwh, float(price))

                flat, chosen, hindsight = day.outcomes
                for outcome in day.outcomes:
                    self._replay(outcome, actual, midnight)
                self.assertEqual([s.power_mw for s in flat.schedule.steps], [4] * 24)
                self.assertAlmostEqual(flat.cash, float(4 * sum(actual)), delta=1e-6)
                self.assertAlmostEqual(day.gain_nok, chosen.cash - flat.cash, delta=1e-6)

                best, low, high = _optimum(weekly, actual)
                planned = sum(
                    float(p) * s.power_mw
                    for p, s in zip(weekly, chosen.schedule.steps, strict=True)
                )
                self.assertAlmostEqual(planned, float(best), delta=1e-6)
                self.assertLessEqual(float(low) - 1e-6, chosen.cash)
                self.assertLessEqual(chosen.cash, float(high) + 1e-6)
                if low != high:
                    ambiguous[day.day] = (low, high)
                self.assertAlmostEqual(
                    hindsight.cash, float(_optimum(actual, actual)[0]), delta=1e-6
                )
        # Bounds describe hindsight sensitivity only. Neither selects a policy.
        self.assertEqual(
            ambiguous,
            {
                date(2025, 2, 1): (Decimal("105460.08"), Decimal("105980.40")),
                date(2025, 2, 4): (Decimal("69719.82"), Decimal("69749.86")),
            },
        )

    def _replay(self, outcome, actual, midnight):
        stock, energy, cash = 16.0, 0.0, 0.0
        for h, (step, price) in enumerate(zip(outcome.schedule.steps, actual, strict=True)):
            with self.subTest(policy=outcome.name, hour=h):
                start = midnight + h * HOUR
                self.assertEqual((step.start, step.end), (start, start + HOUR))
                mw = step.power_mw
                self.assertTrue(-1e-7 <= mw <= 10 + 1e-7)
                self.assertAlmostEqual(step.flow_m3s, mw)
                self.assertAlmostEqual(step.spill_m3s, 0)
                stock += 4 - mw
                self.assertTrue(-1e-7 <= stock <= 32 + 1e-7)
                self.assertAlmostEqual(step.end_storage_m3, stock * 3600, delta=1e-6)
                self.assertAlmostEqual(step.energy_mwh, mw)
                self.assertAlmostEqual(step.revenue, float(price) * mw, delta=1e-6)
                cash += float(price) * mw
                energy += mw
        self.assertAlmostEqual(stock, 16)
        self.assertAlmostEqual(energy, 96)
        self.assertAlmostEqual(outcome.totals.energy_mwh, energy)
        self.assertAlmostEqual(outcome.totals.released_m3, 96 * 3600, delta=1e-6)
        self.assertAlmostEqual(outcome.totals.final_storage_m3, 16 * 3600, delta=1e-6)
        self.assertAlmostEqual(outcome.totals.spill_m3, 0, delta=1e-6)
        self.assertAlmostEqual(outcome.schedule.objective, cash, delta=1e-6)
        self.assertAlmostEqual(outcome.cash, cash, delta=1e-6)
