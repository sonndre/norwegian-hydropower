"""Forward stock DP for committed dispatch, forecast ties and full-window hindsight."""

import unittest
from itertools import pairwise

from tests.audit_water_forecasts import HOUR, SUMMER, WINTER, midnight, observations

POLICIES = ("fixed", "mean", "scenario", "perfect")
OPTIONS = [[(g, s + 4 - g) for g in range(11) if 0 <= s + 4 - g <= 32] for s in range(33)]


def forward(opening, quotes, actual):
    """Keep min and max realized cash only among equally best forecast paths."""
    states = {opening: (0, 0, 0)}
    for price, spot in zip(quotes, actual, strict=True):
        next_states = {}
        for stock, (value, low, high) in states.items():
            for generation, closing in OPTIONS[stock]:
                score = value + price * generation
                prior = next_states.get(closing)
                if prior is None or score > prior[0]:
                    cash = spot * generation
                    next_states[closing] = score, low + cash, high + cash
                elif score == prior[0]:
                    cash = spot * generation
                    next_states[closing] = (
                        score,
                        min(low + cash, prior[1]),
                        max(high + cash, prior[2]),
                    )
        states = next_states
    return states


class WaterLedger(unittest.TestCase):
    def test_negative_price_and_tie(self):
        # Eight MWh can be sold in either hour or shared between them.
        self.assertEqual(forward(16, [3, 3], [-2, 4])[16], (24, -16, 32))
        self.assertEqual(forward(16, [3, 2], [-2, 4])[16], (24, -16, -16))

    def test_each_dispatch_and_hindsight(self):
        self.check_dispatch(SUMMER)

    def test_winter_dispatch_and_hindsight(self):
        self.check_dispatch(WINTER)

    def check_dispatch(self, study):
        hourly = study.rows("hourly.csv", "day", "start_utc")
        daily = study.rows("daily.csv", "day", "policy")
        totals = study.rows("totals.csv", "policy")
        stocks = dict.fromkeys(POLICIES, 16)
        prefixes = {p: [(0, 0, 0, 0)] for p in POLICIES}
        realized = []
        for day in study.days:
            slots = [
                hourly.pop((str(day), (midnight(day) + i * HOUR).isoformat())) for i in range(24)
            ]
            forecast = [int(r["forecast_ticks"]) for r in slots]
            actual = list(observations(study, day).values())
            realized.extend(actual)
            by_opening = {}
            for p in POLICIES:
                opening = stocks[p]
                mw = [int(r[p + "_mw"]) for r in slots]
                for g in mw:
                    stocks[p] += 4 - g
                    self.assertTrue(0 <= g <= 10 and 0 <= stocks[p] <= 32, (day, p))
                cash = sum(g * q for g, q in zip(mw, actual, strict=True))
                low = high = cash
                if p != "perfect":
                    if opening not in by_opening:
                        by_opening[opening] = forward(opening, forecast, actual)
                    best, low, high = by_opening[opening][stocks[p]]
                    planned = sum(g * q for g, q in zip(mw, forecast, strict=True))
                    self.assertEqual(planned, best, (day, p))
                    self.assertTrue(low <= cash <= high, (day, p))
                    row = daily.pop((str(day), p))
                    fields = (
                        "opening_mwh",
                        "closing_mwh",
                        "mwh",
                        "forecast_cash_ticks",
                        "cash_ticks",
                        "low_ticks",
                        "high_ticks",
                    )
                    self.assertEqual(
                        tuple(int(row[k]) for k in fields),
                        (opening, stocks[p], sum(mw), best, cash, low, high),
                        (day, p),
                    )
                e, c, lo, hi = prefixes[p][-1]
                prefixes[p].append((e + sum(mw), c + cash, lo + low, hi + high))

        # No forced midnight stocks in the full-horizon upper bound.
        perfect = forward(16, realized, realized)[16][0]
        self.assertEqual(prefixes["perfect"][-1][1], perfect)
        for p in POLICIES:
            self.assertEqual(stocks[p], 16)
            row = totals.pop((p,))
            fields = ("mwh", "cash_ticks", "low_ticks", "high_ticks")
            self.assertEqual(tuple(int(row[k]) for k in fields), prefixes[p][-1])
            self.assertLessEqual(prefixes[p][-1][-1], perfect)
        self.assertFalse(hourly or daily or totals)
        self.check_periods(study, prefixes)

    def check_periods(self, study, prefixes):
        days = study.days
        periods = study.rows("periods.csv", "left", "right", "start", "end")
        for left, right in (("scenario", "fixed"), ("scenario", "mean"), ("mean", "fixed")):
            a, b = prefixes[left], prefixes[right]
            # Identical inflow and opening make equal cumulative MWh equivalent to equal stock.
            cuts = [i for i in range(len(a)) if a[i][0] == b[i][0]]
            self.assertEqual((cuts[0], cuts[-1]), (0, len(days)))
            for i, j in pairwise(cuts):
                row = periods.pop((left, right, str(days[i]), str(days[j - 1])))
                self.assertEqual(int(row["days"]), j - i)
                self.assertEqual(int(row["mwh_each"]), a[j][0] - a[i][0])
                difference = (a[j][1] - a[i][1]) - (b[j][1] - b[i][1])
                self.assertEqual(int(row["difference_ticks"]), difference)
        self.assertFalse(periods)
