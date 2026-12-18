"""Validated NO5 hourly snapshots. Local days can have 23, 24 or 25 source hours."""

import json
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from zoneinfo import ZoneInfo

from .model import Interval

OSLO = ZoneInfo("Europe/Oslo")
HOUR = timedelta(hours=1)
WEEK = timedelta(days=7)
DATES = tuple(date(2025, 1, 25) + timedelta(days=i) for i in range(35))
DELIVERY = DATES[7:]
DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "no5"
HOLDOUT_DIR = DATA_DIR.with_name("no5-holdout")
HOLDOUT_DAYS = tuple(date(2025, 4, 1) + timedelta(days=i) for i in range(183))
HOLDOUT_DATES = (date(2025, 3, 23), *(d - WEEK for d in HOLDOUT_DAYS[:7]), *HOLDOUT_DAYS)


def source(day: date) -> str:
    return f"https://www.hvakosterstrommen.no/api/v1/prices/{day:%Y/%m-%d}_NO5.json"


def source_grid(day: date) -> tuple[datetime, ...]:
    """Count physical intervals between Oslo midnights on the UTC timeline."""
    opening = datetime.combine(day, time.min, OSLO).astimezone(UTC)
    closing = datetime.combine(day + timedelta(days=1), time.min, OSLO).astimezone(UTC)
    return tuple(opening + hour * HOUR for hour in range((closing - opening) // HOUR))


def grid(day: date) -> tuple[datetime, ...]:
    """The two experiments schedule only complete, ordinary 24-hour delivery days."""
    starts = source_grid(day)
    if len(starts) != 24:
        raise ValueError(f"{day} is outside the 24-hour forecast contract")
    return starts


def parse_day(day: date, raw: bytes) -> tuple[Interval, ...]:
    rows = json.loads(raw, parse_float=Decimal)
    starts = source_grid(day)
    if not isinstance(rows, list) or len(rows) != len(starts):
        raise ValueError(f"{day} requires {len(starts)} NO5 prices")
    periods = []
    for i, row in enumerate(rows):
        try:
            start = datetime.fromisoformat(row["time_start"])
            end = datetime.fromisoformat(row["time_end"])
            price = row["NOK_per_kWh"]
            if type(price) not in (int, Decimal):
                raise ValueError("expected a finite numeric NOK_per_kWh")
            periods.append(Interval(start, end, float(price * 1000)))
        except (KeyError, TypeError, ValueError, ArithmeticError) as exc:
            raise ValueError(f"{day} row {i + 1} invalid NO5 price record: {exc}") from exc
    periods.sort(key=lambda p: p.start)
    for i, (slot, expected) in enumerate(zip(periods, starts, strict=True)):
        # During the warm-up the publisher ends both 02:00 rows at 03:00 CET.
        # Only shorten the first when both distinct starts and the common end
        # are exactly as observed. The original response stays byte-for-byte intact.
        if (
            day == date(2025, 10, 26)
            and expected == datetime(2025, 10, 26, 0, tzinfo=UTC)
            and slot.start == expected
            and periods[i + 1].start == expected + HOUR
            and slot.end == periods[i + 1].end == expected + 2 * HOUR
        ):
            slot = periods[i] = Interval(slot.start, expected + HOUR, slot.price_per_mwh)
        if slot.start != expected or slot.end != expected + HOUR:
            raise ValueError(f"{day} missing, duplicate or misaligned hour at {expected}")
    return tuple(periods)


def load_prices(
    folder: Path = DATA_DIR, *, dates: tuple[date, ...] = DATES
) -> dict[date, tuple[Interval, ...]]:
    """Verify exact response bytes and the full local time grid before any optimization."""
    manifest = json.loads((folder / "manifest.json").read_bytes())
    if sorted(manifest) != [str(day) for day in dates]:
        raise ValueError(f"expected precisely {len(dates)} days of NO5 source metadata")
    days = {}
    for day in dates:
        record = manifest[str(day)]
        data = (folder / f"{day}_NO5.json").read_bytes()
        if record["url"] != source(day) or sha256(data).hexdigest() != record["sha256"]:
            raise ValueError(f"{day} source or SHA-256 mismatch")
        days[day] = parse_day(day, data)
    return days


def load_holdout(folder: Path = HOLDOUT_DIR) -> dict[date, tuple[Interval, ...]]:
    return load_prices(folder, dates=HOLDOUT_DATES)
