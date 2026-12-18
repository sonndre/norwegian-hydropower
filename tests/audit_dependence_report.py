"""Check the published cash bridge and tie range directly from daily records."""

import json
import unittest

from hydropower.protocol import ROOT
from tests.audit_dependence_replay import STUDY

OUTPUT = ROOT / "build/dependence"


class DependenceReport(unittest.TestCase):
    def test_headline_and_tie_range(self):
        metrics = json.loads((OUTPUT / "metrics.json").read_bytes())
        left = [r for r in STUDY.records("daily.csv") if r["policy"] == "scenario"]
        right = STUDY.records("shuffled.csv")
        low = high = net = 0
        for day, a, b in zip(STUDY.days, left, right, strict=True):
            self.assertEqual((a["day"], b["day"]), (str(day), str(day)))
            for r in (a, b):
                self.assertEqual(r["closing_mwh"], r["last_optimal_mwh"])
            net += int(a["cash_ticks"]) - int(b["cash_ticks"])
            low += int(a["low_ticks"]) - int(b["high_ticks"])
            high += int(a["high_ticks"]) - int(b["low_ticks"])
        self.assertEqual((low, net, high), (51_547_400, 51_547_400, 51_798_600))
        self.assertEqual(
            (metrics["low_ticks"], metrics["difference_ticks"], metrics["high_ticks"]),
            (low, net, high),
        )
        self.assertEqual(metrics["energy_each_mwh"], 12_768)
        self.assertEqual(
            metrics["gross_ticks"]["fixed"] - metrics["gross_ticks"]["scenario"], 161_684_000
        )

    def test_opening_money_moves_in_only_two_hours(self):
        hours = STUDY.records("hourly.csv")[:48]
        other = STUDY.records("dispatch.csv")[:48]
        changes = []
        for a, b in zip(hours, other, strict=True):
            self.assertEqual(a["start_utc"], b["start_utc"])
            delta = int(a["scenario_mw"]) - int(b["shuffled_mw"])
            if delta:
                changes.append((a["start_utc"], delta, int(a["actual_ticks"])))
        self.assertEqual(
            changes,
            [
                ("2025-05-19T19:00:00+00:00", 4, 3_431_200),
                ("2025-05-19T22:00:00+00:00", -4, 337_400),
            ],
        )
        first = STUDY.records("matched.csv")[0]
        self.assertEqual(int(first["difference_ticks"]), sum(q * p for _, q, p in changes))
        self.assertEqual(int(first["mwh_each"]), 204)
