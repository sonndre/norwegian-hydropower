"""Replay the two-hour illustration from its published CSVs and standalone demo."""

import csv
import json
import re
import unittest
from decimal import Decimal
from pathlib import Path

RUN = Path(__file__).resolve().parents[1] / "results" / "inflow"
INFLOW = {"dry": (0, 1), "normal": (1, 1), "wet": (1, 4)}
PROBABILITY = {"dry": Decimal(".25"), "normal": Decimal(".50"), "wet": Decimal(".25")}
# For these promises the second hour pays more. Wet must also empty the
# store before hour two, generate at its rating and bypass the last MWh.
OUTPUT = {"dry": (0, 1), "normal": (0, 2), "wet": (2, 2)}


def _rows(name):
    with (RUN / name).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def _settle(h, promised, produced):
    short, extra = max(promised - produced, 0), max(produced - promised, 0)
    forward = promised * (50, 100)[h]
    cost = short * (100, 180)[h]
    credit = extra * (30, 80)[h]
    return short, extra, forward, cost, credit, forward + credit - cost


class InflowLedgerTests(unittest.TestCase):
    def test_water_common_commitments_and_cash(self):
        rows = _rows("ledger.csv")
        ledger = {(r["policy"], r["scenario"], int(r["hour"])): r for r in rows}
        self.assertEqual((len(rows), len(ledger)), (18, 18))
        common = {"mean": (Decimal("0.5"), 2), "optimal": (0, 1)}
        fields = (
            "shortfall_mwh",
            "surplus_mwh",
            "forward_nok",
            "shortfall_cost_nok",
            "surplus_credit_nok",
            "net_nok",
        )
        for policy, expected in (("mean", Decimal("153.75")), ("optimal", 175), ("perfect", 200)):
            total = 0
            for scenario, probability in PROBABILITY.items():
                promises = common.get(policy, OUTPUT[scenario])
                stock = 1
                for h, q in enumerate(promises):
                    row = ledger[policy, scenario, h + 1]
                    self.assertEqual(Decimal(row["probability"]), probability)
                    self.assertEqual(Decimal(row["commitment_mwh"]), q)
                    inflow = Decimal(row["inflow_mwh"])
                    generation = Decimal(row["generation_mwh"])
                    bypass = Decimal(row["bypass_mwh"])
                    self.assertEqual(inflow, INFLOW[scenario][h])
                    self.assertEqual(generation, OUTPUT[scenario][h])
                    self.assertTrue(0 <= bypass <= 1)
                    self.assertEqual(Decimal(row["overflow_mwh"]), 0)
                    stock += inflow - generation - bypass
                    self.assertTrue(0 <= stock <= 2)
                    self.assertEqual(Decimal(row["closing_mwh"]), stock)
                    self.assertEqual(
                        tuple(Decimal(row[k]) for k in fields), _settle(h, q, generation)
                    )
                    total += probability * Decimal(row["net_nok"])
                self.assertEqual(stock, 1)
            self.assertEqual(total, expected)

    def test_all_probability_settings_and_embedded_plans(self):
        html = (RUN / "index.html").read_text(encoding="utf-8")
        script = re.findall(r'<script[^>]*\bid="plans"[^>]*>(.*?)</script>', html, re.DOTALL)
        self.assertEqual(len(script), 1)
        plans = json.loads(script[0], parse_float=Decimal)
        rows = _rows("probability.csv")
        self.assertEqual((len(rows), len(plans)), (101, 101))
        self.assertEqual({int(r["dry_percent"]) for r in rows}, set(range(101)))
        for r in rows:
            percent = int(r["dry_percent"])
            dry = Decimal(percent) / 100
            normal = 2 * (1 - dry) / 3
            weights = {"dry": dry, "normal": normal, "wet": (1 - dry) / 3}
            demo = plans[percent]
            mean = (Decimal(r["mean_h1"]), Decimal(r["mean_h2"]))
            optimal = (Decimal(r["optimal_h1"]), Decimal(r["optimal_h2"]))
            # Mean water is 3 - 2p. Fill the higher-price hour first.
            self.assertEqual(mean, (max(0, 1 - 2 * dry), min(2, 3 - 2 * dry)))
            self.assertEqual(optimal[0], 0)
            # Marginal cash above a 1 MWh second-hour promise is 20 - 100p.
            if percent == 20:
                self.assertTrue(1 <= optimal[1] <= 2)
            else:
                self.assertEqual(optimal[1], 2 if percent < 20 else 1)
            self.assertEqual(tuple(demo["mean"]), mean)
            self.assertEqual(tuple(demo["optimal"]), optimal)
            for policy, common in (("mean", mean), ("optimal", optimal), ("perfect", None)):
                total = 0
                for scenario, probability in weights.items():
                    generation = OUTPUT[scenario]
                    promises = common if common is not None else generation
                    for h, q in enumerate(promises):
                        total += probability * _settle(h, q, generation[h])[-1]
                key = policy + "_nok"
                self.assertAlmostEqual(Decimal(r[key]), total, delta=Decimal("1e-8"))
                self.assertEqual(demo[key], Decimal(r[key]))
