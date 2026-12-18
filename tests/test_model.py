import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta

from hydropower.model import Case, Interval
from tests.fixtures import two_hours


class InputTests(unittest.TestCase):
    def setUp(self):
        self.case = two_hours()
        self.first, self.last = self.case.intervals

    def test_invalid_physical_inputs(self):
        for name, value in (
            ("capacity_m3", -1),
            ("initial_m3", -1),
            ("initial_m3", 3601),
            ("terminal_m3", 3601),
            ("terminal_m3", -0.5),
            ("max_flow_m3s", -1),
            ("max_power_mw", -1),
            ("max_spill_m3s", -1),
            ("mwh_per_m3", 0),
            ("capacity_m3", float("inf")),
            ("max_flow_m3s", float("nan")),
            ("initial_m3", True),
            ("terminal_m3", "0"),
        ):
            with self.subTest(name=name, value=value), self.assertRaises(ValueError):
                replace(self.case.plant, **{name: value})

    def test_invalid_observations(self):
        for name, value in (
            ("price_per_mwh", float("nan")),
            ("price_per_mwh", float("-inf")),
            ("price_per_mwh", None),
            ("inflow_m3s", -0.1),
            ("inflow_m3s", float("nan")),
            ("end", self.first.start),
            ("end", self.first.start - timedelta(seconds=1)),
            ("start", self.first.start.replace(tzinfo=None)),
        ):
            with self.subTest(name=name, value=value), self.assertRaises(ValueError):
                replace(self.first, **{name: value})

    def test_misalignment_and_missing_periods(self):
        late = replace(self.last, start=self.last.start + timedelta(minutes=1))
        for slots in ((), (self.first, self.first), (self.last, self.first), (self.first, late)):
            with self.subTest(slots=slots), self.assertRaises(ValueError):
                Case(self.case.plant, slots)

    def test_missing_input_types(self):
        with self.assertRaisesRegex(TypeError, "interval 2"):
            Case(self.case.plant, (self.first, None))
        with self.assertRaisesRegex(TypeError, "Plant"):
            Case(None, self.case.intervals)

    def test_repeated_clock_hour_has_positive_elapsed_time(self):
        interval = Interval(
            datetime.fromisoformat("2025-10-26T02:00:00+02:00"),
            datetime.fromisoformat("2025-10-26T02:00:00+01:00"),
            -20,
        )
        self.assertEqual(interval.seconds, 3600)
        self.assertEqual(interval.start, datetime(2025, 10, 26, tzinfo=UTC))
        self.assertEqual(interval.price_per_mwh, -20)
