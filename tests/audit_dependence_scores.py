"""Check forecast dependence, overnight choices and the value of the next update."""

import unittest
from datetime import date
from itertools import combinations, pairwise

import numpy as np

from tests.audit_dependence_replay import STUDY, reordered
from tests.audit_water_forecasts import DAY, HOUR, midnight
from tests.audit_water_lp import first_day, optimum, stock_values
from tests.audit_winter_scores import crps


def scores(columns, updated):
    """Return the hourly CRPS sum and the variogram numerator in exact units."""
    # Convert before multiplying or squaring. Even a single pair of hours
    # can have a squared spread error larger than a signed 64-bit integer.
    hours = [(tuple(map(int, col)), int(q)) for col, q in zip(columns, updated, strict=True)]
    marginal = sum(crps(col, 14 * q) for col, q in hours)
    joint = 0
    for (a, x), (b, y) in combinations(hours, 2):
        distance = sum(abs(i - j) for i, j in zip(a, b, strict=True))
        joint += (196 * abs(x - y) - distance) ** 2
    return marginal, joint


def target(first, columns):
    """Value all 33 midnight stocks by sorted marginal sales, preferring less on ties."""
    paths = list(zip(*columns, strict=True))
    future = stock_values(paths, 16).sum(axis=0).tolist()
    totals = [196 * a + b for a, b in zip(first, future, strict=True)]
    return totals.index(max(totals))


class DependenceScores(unittest.TestCase):
    def test_equal_marginals_different_spreads(self):
        # Each hour is equally likely to be +2000 or -2000 NOK/MWh. Reverse
        # just the second hour to change every path's spread from 0 to 4000.
        ticks = 20_000_000
        column = np.array([-14 * ticks, 14 * ticks] * 7, dtype=np.int64)
        updated = np.zeros(2, dtype=np.int64)
        flat = scores([column, column], updated)
        opposite = scores([column, column[::-1]], updated)
        self.assertEqual(flat, (2744 * ticks, 0))
        self.assertEqual(opposite, (flat[0], (196 * 2 * ticks) ** 2))
        self.assertGreater(opposite[1], 2**63)

    def test_all_next_issues(self):
        days = STUDY.days
        self.assertEqual(
            (days[0], days[-1], len(days)), (date(2025, 5, 19), date(2025, 9, 28), 133)
        )
        hourly = STUDY.rows("hourly.csv", "day", "start_utc")
        plans = STUDY.rows("daily.csv", "day", "policy")
        quotes = STUDY.rows("scenarios.csv", "day", "origin", "hour")
        results = STUDY.rows("scores.csv", "day")
        self.assertEqual(list(results), [(str(d),) for d in days[:-1]])
        self.assertEqual(len(quotes), 132 * 14 * 24)
        self.assertEqual(len(hourly), 133 * 24)
        forecasts = {}
        for d in days:
            stamps = [(midnight(d) + h * HOUR).isoformat() for h in range(24)]
            forecasts[d] = [int(hourly[str(d), t]["forecast_ticks"]) for t in stamps]

        for day, tomorrow in pairwise(days):
            with self.subTest(day=day):
                origins = [str(day - (13 - j) * DAY) for j in range(14)]
                columns = [
                    tuple(int(quotes[str(day), t, str(h)]["quote_x14"]) for t in origins)
                    for h in range(24)
                ]
                shuffled = reordered(day, quotes).T.tolist()
                for a, b in zip(columns, shuffled, strict=True):
                    self.assertCountEqual(a, b)
                today, updated = forecasts[day], forecasts[tomorrow]
                marginal, original_vs = scores(columns, updated)
                shuffled_marginal, shuffled_vs = scores(shuffled, updated)
                self.assertEqual(marginal, shuffled_marginal)

                plan = plans[str(day), "scenario"]
                opening = int(plan["opening_mwh"])
                first = first_day(today, opening)
                original = target(first, columns)
                other = target(first, shuffled)
                self.assertEqual(original, int(plan["closing_mwh"]))
                # Hold both the D forecast and Scenario opening fixed. Substitute
                # only the next issued D+1 Blend and reoptimize to a common end.
                delta = 0
                if original != other:
                    p = np.asarray(today, dtype=np.int64)
                    future = [196 * np.asarray(updated, dtype=np.int64)]
                    left = optimum(opening, p, future, target=original)
                    right = optimum(opening, p, future, target=other)
                    delta, remainder = divmod(left - right, 196)
                    self.assertEqual(remainder, 0)
                expected = {
                    "day": day,
                    "crps_x2744": marginal,
                    "scenario_vs": original_vs,
                    "shuffled_vs": shuffled_vs,
                    "scenario_target_mwh": original,
                    "shuffled_target_mwh": other,
                    "updated_delta_ticks": delta,
                }
                self.assertEqual(results[str(day),], {k: str(v) for k, v in expected.items()})
