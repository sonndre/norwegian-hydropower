"""Check the two-stage water study against continuous extensive-form LPs."""

import unittest
from collections import defaultdict
from functools import cache

import numpy as np
from scipy.optimize import linprog
from scipy.sparse import coo_matrix, eye, hstack

from tests.audit_water_forecasts import SUMMER, WINTER

SCALE = 14 * 14  # 14 equiprobable branches, each quoted in fourteenths of a tick.


def by_day(study, name):
    groups = defaultdict(list)
    for row in study.records(name):
        groups[row["day"]].append(row)
    return groups


@cache
def network(branches):
    """One release and one closing stock per hour, sharing the first 24 hours."""
    n = 24 * (1 + branches)
    rows = np.arange(1, n)
    parents = np.where(rows % 24 == 0, 23, rows - 1)
    links = coo_matrix((np.ones(n - 1, dtype=np.int64), (rows, parents)), shape=(n, n))
    identity = eye(n, dtype=np.int64)
    # release + stock - parent stock = inflow
    matrix = hstack((identity, identity - links), format="csc")
    bounds = np.zeros((2 * n, 2), dtype=np.int64)
    bounds[:n, 1] = 10
    bounds[n:, 1] = 32
    first_terminal = 47 if branches else 23
    bounds[n + first_terminal :: 24] = 16
    return matrix, bounds


def optimum(opening, today, future, target=None):
    """Maximize expected sales in 1/196 tick units and certify the exact bound."""
    matrix, limits = network(len(future))
    limits = limits.copy()
    n = matrix.shape[0]
    if target is not None:
        limits[n + 23] = target
    rhs = np.full(n, 4, dtype=np.int64)
    rhs[0] += opening
    costs = np.zeros(2 * n, dtype=np.int64)
    costs[:24] = -SCALE * today
    if len(future):
        costs[24:n] = -np.ravel(future)
    result = linprog(costs, A_eq=matrix, b_eq=rhs, bounds=limits, method="highs-ds")
    if not result.success:
        raise AssertionError(result.message)
    # Integral vertices and dual prices let us check the solver in integer arithmetic.
    x = np.rint(result.x).astype(np.int64)
    lo, hi = limits.T
    if not np.array_equal(matrix @ x, rhs) or np.any((x < lo) | (x > hi)):
        raise AssertionError("invalid LP solution")
    dual = np.rint(result.eqlin.marginals).astype(np.int64)
    reduced = costs - matrix.T @ dual
    lower = rhs @ dual + np.minimum(lo * reduced, hi * reduced).sum()
    if costs @ x != lower:
        raise AssertionError("nonzero primal-dual gap")
    return -int(lower)


def stock_values(prices, terminal):
    """Compute every starting stock's value by sorting marginal sale slots."""
    paths = np.atleast_2d(prices)
    low = terminal
    values = np.zeros((len(paths), 1), dtype=np.int64)
    for price in paths[:, ::-1].T:
        # With S + 4 available, retain at least low for a feasible continuation.
        # Each extra unit can use one of ten sale slots or the next unit of
        # storage. The continuation slopes stay decreasing under merge and clip.
        sales = np.repeat(price[:, None], 10, axis=1)
        slopes = np.concatenate((sales, np.diff(values, axis=1)), axis=1)
        slopes.sort(axis=1)
        merged = np.concatenate((values[:, :1], slopes[:, ::-1]), axis=1)
        # Index j now means S + 4 = low + j. Keep only stocks from 0 to 32.
        values = merged.cumsum(axis=1)[:, max(0, 4 - low) : 32 + 4 - low + 1]
        low = max(0, low - 4)
    return values


def first_day(prices, opening):
    # Reverse time and complement storage (32 - S). This preserves the
    # balance equation and swaps fixed opening with fixed terminal stock.
    return stock_values(prices[::-1], 32 - opening)[0, ::-1].tolist()


class WaterLP(unittest.TestCase):
    def test_must_choose_one_stock_before_learning_tomorrow(self):
        today = np.ones(24, dtype=np.int64)
        future = np.repeat([28, -28], 7)[:, None] * today
        # Equally likely +2 and -2 tomorrow cancel at every shared target.
        # Emptying today is optimal. Learning the branch today would give 128.
        self.assertEqual(optimum(16, today, future), 112 * SCALE)
        self.assertEqual(optimum(16, today, future, 32), 80 * SCALE)
        self.assertEqual(optimum(16, today, []), 96 * SCALE)

    def test_every_planning_origin(self):
        self.check_origins(SUMMER)

    def test_winter_planning_origins(self):
        self.check_origins(WINTER)

    def check_origins(self, study):
        days = [str(day) for day in study.days]
        hours, daily = by_day(study, "hourly.csv"), by_day(study, "daily.csv")
        branches, curves = by_day(study, "scenarios.csv"), by_day(study, "curves.csv")
        for dataset in (hours, daily):
            self.assertEqual(set(dataset), set(days))
        for dataset in (branches, curves):
            self.assertEqual(set(dataset), set(days[:-1]))
        openings = dict.fromkeys(("fixed", "mean", "scenario"), 16)
        for day in days:
            with self.subTest(day=day):
                slots = sorted(hours[day], key=lambda r: r["start_utc"])
                self.assertEqual(len(slots), 24)
                today = np.array([int(r["forecast_ticks"]) for r in slots], dtype=np.int64)
                self.assertCountEqual([r["policy"] for r in daily[day]], list(openings))
                plans = {r["policy"]: r for r in daily[day]}
                for policy, row in plans.items():
                    opening = int(row["opening_mwh"])
                    self.assertEqual(opening, openings[policy])
                    power = np.array([int(r[policy + "_mw"]) for r in slots], dtype=np.int64)
                    stocks = opening + np.cumsum(4 - power)
                    self.assertTrue(np.all((0 <= power) & (power <= 10)))
                    self.assertTrue(np.all((0 <= stocks) & (stocks <= 32)))
                    self.assertEqual(stocks[-1], int(row["closing_mwh"]))
                    self.assertEqual(today @ power, int(row["forecast_cash_ticks"]))
                    openings[policy] = int(stocks[-1])
                    if policy == "fixed" or day == days[-1]:
                        target = 16 if day == days[-1] else 4
                        self.assertEqual(stocks[-1], target)
                        self.assertEqual(int(row["last_optimal_mwh"]), target)
                        self.assertEqual(
                            optimum(opening, today, [], target=target), SCALE * (today @ power)
                        )

                if day == days[-1]:
                    self.assertTrue(all(r["tail_ticks"] == "" for r in slots))
                    self.assertEqual(plans["scenario"]["mean_target_mwh"], "")
                    self.assertEqual(plans["scenario"]["planning_gain_x196"], "")
                    continue
                self.check_plans(today, slots, plans, branches[day], curves[day])

    def check_plans(self, today, slots, plans, branches, curves):
        paths = defaultdict(dict)
        for r in branches:
            paths[r["origin"]][int(r["hour"])] = int(r["quote_x14"])
        self.assertEqual(len(branches), 14 * 24)
        self.assertEqual(len(paths), 14)
        quotes = np.array([[p[h] for h in range(24)] for p in paths.values()], dtype=np.int64)
        tail = np.array([int(r["tail_ticks"]) for r in slots], dtype=np.int64)
        np.testing.assert_array_equal(quotes.sum(axis=0), SCALE * tail)
        mean_prices = [SCALE * tail]

        curve = sorted(curves, key=lambda r: int(r["stock_mwh"]))
        self.assertEqual([int(r["stock_mwh"]) for r in curve], list(range(33)))
        first = [int(r["today_ticks"]) for r in curve]
        mean = [int(r["mean_ticks"]) for r in curve]
        expected = [int(r["expected_x196"]) for r in curve]
        rolling, plan = plans["mean"], plans["scenario"]
        opening = int(plan["opening_mwh"])
        self.assertEqual(first_day(today, opening), first)
        self.assertEqual(stock_values(tail, 16)[0].tolist(), mean)
        self.assertEqual(stock_values(quotes, 16).sum(axis=0).tolist(), expected)

        # Rolling Mean may enter today with different water. Price its actual
        # decision from that stock before comparing both rules on equal terms.
        start = int(rolling["opening_mwh"])
        values = first_day(today, start)
        objectives = [values[k] + mean[k] for k in range(33)]
        target = objectives.index(max(objectives))
        self.assertEqual(target, int(rolling["closing_mwh"]))
        self.assertEqual(
            32 - objectives[::-1].index(max(objectives)), int(rolling["last_optimal_mwh"])
        )
        self.assertEqual(values[target], int(rolling["forecast_cash_ticks"]))
        self.assertEqual(optimum(start, today, mean_prices), SCALE * objectives[target])

        deterministic = [SCALE * (first[s] + mean[s]) for s in range(33)]
        recourse = [SCALE * first[s] + expected[s] for s in range(33)]
        m = deterministic.index(max(deterministic))
        s = recourse.index(max(recourse))
        self.assertEqual(m, int(plan["mean_target_mwh"]))
        self.assertEqual(s, int(plan["closing_mwh"]))
        self.assertEqual(32 - recourse[::-1].index(max(recourse)), int(plan["last_optimal_mwh"]))
        self.assertEqual(first[s], int(plan["forecast_cash_ticks"]))
        self.assertEqual(optimum(opening, today, mean_prices), deterministic[m])
        best = optimum(opening, today, quotes)
        at_mean = optimum(opening, today, quotes, target=m)
        self.assertEqual(best, recourse[s])
        self.assertEqual(at_mean, recourse[m])
        gain = best - at_mean
        self.assertEqual(gain, int(plan["planning_gain_x196"]))
        # The change of target can earn at most the extra flexibility it unlocks.
        flexibility = [expected[k] - SCALE * mean[k] for k in range(33)]
        self.assertGreaterEqual(min(flexibility), 0)
        self.assertTrue(0 <= gain <= flexibility[s] - flexibility[m])
