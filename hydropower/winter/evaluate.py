"""Reuse the frozen decision rules with a second, independent stock trajectory."""

import csv
import json
from datetime import datetime

from hydropower.hydrology.source import checked
from hydropower.protocol import ROOT
from hydropower.transfer.opening import local_profiles
from hydropower.water.evaluate import simulate
from hydropower.water.receipt import DAYS as SUMMER

from .diagnostics import analyze
from .opening import DATA, DAYS, RECEIPT, prepare, rules

OPENING = "4541663e9b907f98177e5b123ce2f909ce46a96a93e68e0ad5b9f48762dd9240"
PRICES = "1d687ca7152804fc778c1c672a0852383f51f986a32813a48eb6315495f4b2f7"


def sources():
    warm, record, previous = prepare()
    saved = json.loads(checked(RECEIPT, OPENING))
    when = datetime.fromisoformat(saved.pop("saved_utc"))
    if record != saved:
        raise ValueError("winter opening differs from its receipt")
    dates, changes, stamps = local_profiles(DATA / "day-ahead", DAYS, PRICES)
    if changes or not previous < when < min(stamps) or any(len(p.ticks) != 24 for p in dates):
        raise ValueError("unexpected market intervals or retrieval sequence")
    return warm, dates, saved


def reference():
    folder = ROOT / "results/water"
    files = json.loads(checked(folder / "run.json", rules()["original_report_sha256"]))["files"]
    return {
        name: list(
            csv.DictReader(
                checked(ROOT / "build/water" / name, digest).decode("utf-8").splitlines()
            )
        )
        for name, digest in files.items()
        if name.endswith(".csv")
    }


def evaluate():
    records = simulate(*sources(), days=DAYS)
    winter, current = analyze("winter", records, DAYS)
    summer, prior = analyze("summer", reference(), SUMMER)
    records["updates.csv"] = summer + winter
    return records, {"summer": prior, "winter": current}
