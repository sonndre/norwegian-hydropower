"""A plausible status and cash figure must never override conservation of water."""

import unittest
from dataclasses import replace

from hydropower.model import Result, Schedule, Status, Step
from hydropower.verify import VerificationError, verify
from tests.fixtures import two_hours


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.case = two_hours()
        first, last = self.case.intervals
        # These tests also run under python -S, with no optimizer installed.
        self.schedule = Schedule(
            (
                Step(first.start, first.end, 0, 0, 3600, 0, 0, 0),
                Step(last.start, last.end, 1, 0, 0, 0.9, 0.9, 720),
            ),
            720,
        )

    def test_hand_schedule_needs_no_solver(self):
        totals = verify(self.case, self.schedule)
        self.assertEqual(totals.released_m3, 3600)
        self.assertAlmostEqual(totals.energy_mwh, 0.9)
        self.assertAlmostEqual(totals.revenue, 720)

    def test_invented_water_is_localized_despite_optimal_status(self):
        first, last = self.schedule.steps
        bad = replace(self.schedule, steps=(replace(first, end_storage_m3=3599), last))
        labelled_optimal = Result(Status.OPTIMAL, bad, "claimed optimum")
        self.assertEqual(labelled_optimal.status, Status.OPTIMAL)
        with self.assertRaisesRegex(VerificationError, "interval 1.*storage.*3600.*3599.*m³"):
            verify(self.case, labelled_optimal.schedule)

    def test_cannot_sell_the_same_water_twice(self):
        first, last = self.schedule.steps
        extra = replace(
            first, flow_m3s=1, power_mw=0.9, energy_mwh=0.9, revenue=180, end_storage_m3=0
        )
        bad = replace(self.schedule, steps=(extra, last), objective=900)
        with self.assertRaisesRegex(VerificationError, "interval 2.*storage.*-3600.*m³"):
            verify(self.case, bad)

    def test_corrupt_power_energy_cash_and_physical_bounds(self):
        first, last = self.schedule.steps
        for field, value, label in (
            ("power_mw", 1.8, "power"),
            ("energy_mwh", 0.2, "energy"),
            ("revenue", 800, "revenue"),
            ("energy_mwh", float("nan"), "energy"),
            ("flow_m3s", 1.1, "turbine volume"),
            ("flow_m3s", -0.1, "turbine volume"),
            ("spill_m3s", 0.1, "spill volume"),
            ("start", first.start, "expected"),
        ):
            with self.subTest(field=field, value=value):
                changed = replace(last, **{field: value})
                with self.assertRaisesRegex(VerificationError, f"interval 2.*{label}"):
                    verify(self.case, replace(self.schedule, steps=(first, changed)))

    def test_truncated_schedule_changed_target_or_rating(self):
        with self.assertRaisesRegex(VerificationError, "interval 2.*steps"):
            verify(self.case, replace(self.schedule, steps=self.schedule.steps[:1]))
        for changes, label in (
            ({"terminal_m3": 1800}, "terminal storage"),
            ({"max_power_mw": 0.5}, "generator rating"),
        ):
            case = replace(self.case, plant=replace(self.case.plant, **changes))
            with self.assertRaisesRegex(VerificationError, f"interval 2.*{label}"):
                verify(case, self.schedule)
