"""Seal the first three operating schedules before scoring any new NO3 date."""

import json
from datetime import UTC, date, datetime
from hashlib import sha256

from hydropower.forecast import DAY
from hydropower.hydrology.source import checked
from hydropower.protocol import ROOT
from hydropower.ridge.issue import DAYS as PRIOR_DAYS
from hydropower.ridge.issue import STUDIES
from hydropower.transfer.opening import local_profiles

from .model import END, HISTORY, POLICIES, plan

DESIGN = "cc03e322ab30940b01223a5686d0c73786faa49a42fe6c7ddada71fc3bc6dee2"
START = date(2024, 5, 1)
DAYS = tuple(START + i * DAY for i in range(112))
DATA = ROOT / "data/no3-water"
RECEIPT = STUDIES / "no3-water-presaved.json"


def history():
    design = json.loads(checked(STUDIES / "no3-water-v1.json", DESIGN))
    profiles, _, stamps = local_profiles(
        ROOT / "data/no3-transfer/day-ahead", PRIOR_DAYS, design["prior_manifest_sha256"]
    )
    warm = profiles[-HISTORY:]
    if (
        design["history"] != [str(warm[0].day), str(warm[-1].day)]
        or warm[-1].day + DAY != START
        or design["test"] != [str(START), str(DAYS[-1])]
        or design["days"] != len(DAYS)
        or design["policies"] != list(POLICIES)
    ):
        raise ValueError("water study differs from predeclared rules")
    return warm, max(stamps)


def first(warm):
    f, curves, choices = plan(START, warm, dict.fromkeys(POLICIES, END), final=False)
    files = (
        "water/model.py",
        "water/receipt.py",
        "carry.py",
        "forecast.py",
        "prices.py",
        "walk_forward.py",
        "backtest.py",
        "model.py",
        "solver.py",
        "verify.py",
        "dispatch_audit.py",
        "transfer/opening.py",
        "ridge/issue.py",
        "settlement.py",
        "hydrology/source.py",
    )
    return {
        "design_sha256": DESIGN,
        "source_sha256": {
            k: sha256((ROOT / "hydropower" / k).read_bytes()).hexdigest() for k in files
        },
        "day": str(START),
        "latest_price": str(warm[-1].day),
        "weight": str(f.weight),
        "forecast_ticks": list(f.today.ticks),
        "tail_ticks": list(f.tomorrow.ticks),
        "quotes_x14": [list(q) for q in f.quotes],
        "today_ticks": list(choices["scenario"].curve),
        "mean_ticks": list(curves.mean),
        "expected_x196": list(curves.expected),
        "optima_mwh": {p: list(d.optima) for p, d in choices.items()},
        "mw": {p: list(d.mw) for p, d in choices.items()},
    }


def save():
    if DATA.exists() or RECEIPT.exists():
        raise FileExistsError("a decision or test archive already exists")
    warm, latest = history()
    record = first(warm)
    now = datetime.now(UTC).replace(microsecond=0)
    if now <= latest:
        raise ValueError("history must precede opening decision")
    record["saved_utc"] = now.isoformat()
    with RECEIPT.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(record, indent=2) + "\n")
    return sha256(RECEIPT.read_bytes()).hexdigest()
