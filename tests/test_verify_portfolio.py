"""Daily-ledger checks without simulator dependencies or writes to saved evidence."""

import unittest
from unittest.mock import patch

from verify_portfolio import read, verify


class PortfolioVerification(unittest.TestCase):
    def test_public_ledgers(self):
        gaps = verify()
        self.assertEqual(len(gaps), 10)
        self.assertEqual(gaps["water", "scenario", "fixed"], -126_507_800)

    def test_one_day_can_balance_while_breaking_continuity(self):
        def altered(path):
            rows = read(path)
            if path.name == "shuffled.csv":
                for field in ("opening_mwh", "closing_mwh"):
                    rows[1][field] = str(int(rows[1][field]) + 1)
            return rows

        with (
            patch("verify_portfolio.read", altered),
            self.assertRaisesRegex(ValueError, "discontinuous storage"),
        ):
            verify()

    def test_offsetting_sales_errors_preserve_the_headline(self):
        def altered(path):
            rows = read(path)
            if path.name == "matched.csv":
                for row, delta in zip(rows[:2], (1, -1), strict=True):
                    row["difference_ticks"] = str(int(row["difference_ticks"]) + delta)
            return rows

        with (
            patch("verify_portfolio.read", altered),
            self.assertRaisesRegex(ValueError, "dependence/matched.csv"),
        ):
            verify()
