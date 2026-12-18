"""Predeclared experiment boundaries shared by acquisition and offline evaluation."""

from datetime import date, timedelta
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RULES = ROOT / "studies" / "walk-forward-v1.json"
FINGERPRINT = "d038ef069a4b1029c71c136124e9eb678cabaaffe9b33f54072c318ee65baac7"
ALL_DAYS = tuple(date(2025, 10, 1) + timedelta(days=i) for i in range(396))
TEST_DAYS = ALL_DAYS[31:]
SOURCE = ROOT / "data" / "no5-walk-forward"
CARRY_RULES = ROOT / "studies" / "carryover-v1.json"
CARRY_HASH = "9670a275acbff09b9b9f4377f2b6731143e2b5e29072448751e05633243e7ca0"
VALIDATION_RULES = ROOT / "studies" / "overnight-validation-v1.json"
VALIDATION_HASH = "dce7ceeca724692ffb5d90a0bebd424eef26ad4d33c1abc1259b5cc39aaedba1"
VALIDATION_DAYS = tuple(date(2026, 11, 1) + timedelta(days=i) for i in range(45))
VALIDATION_SOURCE = ROOT / "data" / "no5-overnight"


def check_protocol() -> None:
    if sha256(RULES.read_bytes()).hexdigest() != FINGERPRINT:
        raise ValueError("walk-forward protocol has changed. Use a new study ID.")


def check_carry_rules() -> None:
    check_protocol()
    for path, expected in ((CARRY_RULES, CARRY_HASH), (VALIDATION_RULES, VALIDATION_HASH)):
        if sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError(f"{path.name} has changed. Use a new study ID.")
