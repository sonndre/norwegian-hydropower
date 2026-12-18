"""Issue one immutable decision before requesting the 133 NO3 delivery profiles."""

import json
from datetime import UTC, date, datetime
from hashlib import sha256

from hydropower.forecast import DAY
from hydropower.hydrology.source import checked
from hydropower.protocol import ROOT
from hydropower.transfer.opening import local_profiles
from hydropower.water.model import END, HISTORY, POLICIES, plan
from hydropower.water.receipt import RECEIPT as ORIGINAL

from .model import alternative

RULE = "e3a043827d43fa09e6c39f8ad8b70c367b4d5df5fe023f652b884a200e4fde54"
WARM = "b5cd981d25ca55671e58424332ad2776ec10473cad87b0cdce4242c93aa54706"
DESIGN = ROOT / "studies/no3-dependence-v1.json"
RECEIPT = ROOT / "studies/no3-dependence-presaved.json"
DATA = ROOT / "data/no3-dependence"
FIRST = date(2025, 5, 19)
DAYS = tuple(FIRST + i * DAY for i in range(133))
PRIOR = tuple(FIRST - i * DAY for i in range(HISTORY, 0, -1))


def prepare():
    rules = json.loads(checked(DESIGN, RULE))
    if (
        rules["area"] != "NO3"
        or rules["history"] != [str(PRIOR[0]), str(PRIOR[-1])]
        or rules["test"] != [str(DAYS[0]), str(DAYS[-1])]
    ):
        raise ValueError("unexpected NO3 dates")
    reference = json.loads(checked(ORIGINAL, rules["reference_receipt_sha256"]))
    code = ROOT / "hydropower"
    sources = reference["source_sha256"]
    for name, digest in sources.items():
        checked(code / name, digest)
    for name in (
        "water/evaluate.py",
        "winter/diagnostics.py",
        "dependence/model.py",
        "dependence/opening.py",
    ):
        sources[name] = sha256((code / name).read_bytes()).hexdigest()
    warm, corrections, stamps = local_profiles(DATA / "history", PRIOR, WARM)
    if corrections or any(len(p.ticks) != 24 for p in warm):
        raise ValueError("expected 49 ordinary days")
    f, curves, choices = plan(FIRST, warm, dict.fromkeys(POLICIES, END), final=False)
    paths, mixed, choice = alternative(f, END)
    record = {
        "design_sha256": RULE,
        "history_sha256": WARM,
        "source_sha256": sources,
        "day": str(FIRST),
        "latest_price": str(warm[-1].day),
        "weight": str(f.weight),
        "forecast_ticks": list(f.today.ticks),
        "tail_ticks": list(f.tomorrow.ticks),
        "quotes_x14": [list(path) for path in f.quotes],
        "shuffled_x14": [list(path) for path in paths],
        "today_ticks": list(choice.curve),
        "mean_ticks": list(curves.mean),
        "expected_x196": list(curves.expected),
        "shuffled_x196": list(mixed.expected),
        "optima_mwh": {p: list(d.optima) for p, d in {**choices, "shuffled": choice}.items()},
        "mw": {p: list(d.mw) for p, d in choices.items()},
        "shuffled_mw": list(choice.mw),
    }
    return warm, record, max(stamps)


def save():
    if (DATA / "day-ahead").exists() or RECEIPT.exists():
        raise FileExistsError("test prices or first decision already present")
    _, record, previous = prepare()
    instant = datetime.now(UTC).replace(microsecond=0)
    if instant <= previous:
        raise ValueError("history must precede the opening schedules")
    with RECEIPT.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps({**record, "saved_utc": instant.isoformat()}, indent=2) + "\n")
    return sha256(RECEIPT.read_bytes()).hexdigest()
