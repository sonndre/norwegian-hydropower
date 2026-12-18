"""Replay NO3 scheduling with the same hourly prices but different joint paths."""

import unittest
from datetime import date
from fractions import Fraction
from hashlib import sha256

import numpy as np

from tests import audit_water_forecasts as forecasts
from tests import audit_water_ledger as ledger
from tests import audit_water_lp as lp

STUDY = forecasts.WaterStudy(
    date(2025, 5, 19),
    date(2025, 9, 28),
    "dependence",
    "no3-dependence/history",
    "no3-dependence/day-ahead",
)


def reordered(day, scenarios):
    """Rank the original paths separately in each hour, oldest origin first."""
    origins = [str(day - i * forecasts.DAY) for i in reversed(range(14))]
    columns = []
    for h in range(24):
        ranked = []
        for j, origin in enumerate(origins):
            quote = scenarios.pop((str(day), origin, str(h)))["quote_x14"]
            digest = sha256(f"no3-dependence-v1|{day}|{h}|{j}".encode("ascii")).digest()
            ranked.append((digest, j, int(quote)))
        columns.append([price for _, _, price in sorted(ranked)])
    return np.array(columns, dtype=np.int64).T


class DependenceReplay(unittest.TestCase):
    def test_frozen_forecasts(self):
        forecasts.WaterForecasts().check_price_inputs(STUDY)

    def test_frozen_optimizers(self):
        lp.WaterLP().check_origins(STUDY)

    def test_frozen_settlement(self):
        ledger.WaterLedger().check_dispatch(STUDY)

    def check_target(self, day, opening, slots, scenarios, values, row):
        today = np.array([int(slot["forecast_ticks"]) for slot in slots], dtype=np.int64)
        if day == STUDY.last:
            future = []
            objectives = {16: lp.SCALE * values[16][0]}
        else:
            future = reordered(day, scenarios)
            tail = np.array([int(slot["tail_ticks"]) for slot in slots], dtype=np.int64)
            np.testing.assert_array_equal(future.sum(axis=0), lp.SCALE * tail)
            # Combine the forward DP with marginal sale values from each possible update.
            continuation = lp.stock_values(future, 16).sum(axis=0)
            objectives = {b: lp.SCALE * values[b][0] + int(continuation[b]) for b in range(33)}
        best = max(objectives.values())
        self.assertEqual(lp.optimum(opening, today, future), best, day)
        ties = [b for b, value in objectives.items() if value == best]
        self.assertEqual(int(row["closing_mwh"]), min(ties), day)
        self.assertEqual(int(row["last_optimal_mwh"]), max(ties), day)

    def test_shuffled_dispatch_and_matched_sales(self):
        hourly = STUDY.rows("hourly.csv", "day", "start_utc")
        dispatch = STUDY.rows("dispatch.csv", "day", "start_utc")
        scenarios = STUDY.rows("scenarios.csv", "day", "origin", "hour")
        daily = STUDY.rows("daily.csv", "day", "policy")
        shuffled = STUDY.rows("shuffled.csv", "day", "policy")
        matches = STUDY.rows("matched.csv", "left", "right", "start", "end")
        start = STUDY.first
        stock = 16
        volume_a = volume_b = difference = 0
        for day in STUDY.days:
            keys = [
                (str(day), (forecasts.midnight(day) + h * forecasts.HOUR).isoformat())
                for h in range(24)
            ]
            slots = [hourly.pop(key) for key in keys]
            row = shuffled.pop((str(day), "shuffled"))
            original = daily[str(day), "scenario"]
            self.assertEqual(Fraction(row["weight"]), Fraction(original["weight"]), day)
            self.assertEqual((row["mean_target_mwh"], row["planning_gain_x196"]), ("", ""))
            self.assertEqual(int(row["opening_mwh"]), stock, day)
            forecast = [int(r["forecast_ticks"]) for r in slots]
            actual = list(forecasts.observations(STUDY, day).values())
            values = ledger.forward(stock, forecast, actual)
            self.check_target(day, stock, slots, scenarios, values, row)

            planned = cash = energy = 0
            for h, key in enumerate(keys):
                g = int(dispatch.pop(key)["shuffled_mw"])
                stock += 4 - g
                self.assertTrue(0 <= g <= 10 and 0 <= stock <= 32, key)
                planned += g * forecast[h]
                energy += g
                cash += g * actual[h]
                other = int(slots[h]["scenario_mw"])
                volume_a += other
                volume_b += g
                difference += (other - g) * actual[h]
            best, low, high = values[stock]
            self.assertEqual(planned, best, day)
            self.assertTrue(low <= cash <= high, day)
            fields = (
                "closing_mwh",
                "mwh",
                "forecast_cash_ticks",
                "cash_ticks",
                "low_ticks",
                "high_ticks",
            )
            self.assertEqual(
                tuple(int(row[k]) for k in fields), (stock, energy, best, cash, low, high), day
            )

            # Equal cumulative sales mean equal storage because both receive 4 MWh/h.
            if volume_a == volume_b:
                period = matches.pop(("scenario", "shuffled", str(start), str(day)))
                self.assertEqual(int(period["days"]), (day - start).days + 1)
                self.assertEqual(int(period["mwh_each"]), volume_a)
                self.assertEqual(int(period["difference_ticks"]), difference)
                start = day + forecasts.DAY
                volume_a = volume_b = difference = 0
        self.assertEqual((start, stock), (STUDY.last + forecasts.DAY, 16))
        self.assertFalse(hourly or dispatch or scenarios or shuffled or matches)
