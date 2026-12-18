"""Regression cases for availability, price signs, ties and the terminal budget."""

import json
import unittest
from dataclasses import replace
from datetime import datetime
from unittest.mock import patch

from hydropower.forecast import Profile
from hydropower.water import evaluate, receipt
from hydropower.water.model import (
    END,
    POLICIES,
    STOCKS,
    Continuation,
    outlook,
    plan,
    targets,
    values,
)


class WaterTests(unittest.TestCase):
    def test_constant_prices_and_unreachable_prefixes(self):
        for p in (-7, 0, 13):
            for s in (0, 16, 32):
                self.assertEqual(
                    values((p,) * 24, s, backward=False), tuple(p * (96 + s - b) for b in STOCKS)
                )
                self.assertEqual(
                    values((p,) * 24, s, backward=True), tuple(p * (96 + b - s) for b in STOCKS)
                )
        for s in (-1, 1.5, 33):
            with self.assertRaises(ValueError):
                values((10,) * 24, s, backward=True)

    def test_no_hindsight_in_target_ties(self):
        today = values((10,) * 24, 16, backward=False)
        tail = values((10,) * 24, 16, backward=True)
        curves = Continuation(tail, tuple(196 * v for v in tail))
        for p in ("mean", "scenario"):
            self.assertEqual(targets(today, curves, p), tuple(range(33)))
            self.assertEqual(targets(today, None, p), (16,))
        self.assertEqual(targets(today, curves, "fixed"), (4,))

    def test_reject_future_profiles_and_reissue(self):
        warm, _ = receipt.history()
        current = Profile(receipt.START, 1, (0,) * 24)
        for bad in (warm[:-1], (*warm[1:], current), (*warm[:-1], warm[-2])):
            with self.assertRaises(ValueError):
                outlook(receipt.START, bad, final=False)
        with self.assertRaises(FileExistsError):
            receipt.save()

    def test_receipt_and_prices(self):
        warm, delivery, saved = evaluate.sources()
        manifest = json.loads((receipt.DATA / "manifest.json").read_bytes())
        issued = datetime.fromisoformat(json.loads(receipt.RECEIPT.read_bytes())["saved_utc"])
        self.assertTrue(
            all(datetime.fromisoformat(r["retrieved_at_utc"]) > issued for r in manifest.values())
        )
        self.assertEqual(len(delivery), 112)
        self.assertEqual(warm[-1].day.isoformat(), saved["latest_price"])
        self.assertEqual(saved["optima_mwh"], {"mean": [0], "scenario": [0], "fixed": [4]})
        self.assertEqual(receipt.DAYS[-1].isoformat(), "2024-08-20")

    def test_shift_hidden_prices_through_replay(self):
        warm, delivery, saved = evaluate.sources()
        changed = replace(delivery[1], ticks=tuple(-v + 1000000 for v in delivery[1].ticks))

        def observe(profiles):
            log = []
            original = evaluate.settle_day

            class Done(Exception):
                pass

            def intercept(f, choices, curves, actual):
                if actual.day == receipt.DAYS[2]:
                    raise Done
                sales = original(f, choices, curves, actual)
                log.append((f, curves, choices, [r["cash_ticks"] for r in sales]))
                return sales

            with patch.object(evaluate, "settle_day", intercept), self.assertRaises(Done):
                evaluate.simulate(warm, profiles, saved)
            return log

        before = observe(delivery)
        after = observe((delivery[0], changed, *delivery[2:]))
        self.assertEqual(len(before), 2)
        self.assertEqual(before[0], after[0])
        self.assertEqual(before[1][:-1], after[1][:-1])
        self.assertNotEqual(before[1][-1], after[1][-1])

    def test_final_day_uses_no_tomorrow(self):
        warm, _ = receipt.history()
        f, tail, choices = plan(
            receipt.START, warm, dict(zip(POLICIES, (4, 0, 32), strict=True)), final=True
        )
        self.assertIsNone(tail)
        self.assertIsNone(f.tomorrow)
        self.assertEqual(f.quotes, ())
        for p in choices.values():
            self.assertEqual(p.closing, END)
            self.assertEqual(sum(p.mw), 96 + p.opening - END)
