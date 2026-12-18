"""Sign the first five schedules before importing any historical test observations."""

import json
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from hashlib import sha256

from hydropower.dispatch_audit import audit_dispatch
from hydropower.experiment import commit
from hydropower.forecast import DAY, TICKS, Profile, issue
from hydropower.hydrology.source import checked
from hydropower.prices import HOUR, source, source_grid
from hydropower.protocol import ROOT
from hydropower.settlement import exact
from hydropower.walk_forward import PRIMARY, Decision, market, plan

from .model import NEED, PENALTIES, Selection, select

RULE = "9b30b2a15c2155f6ac106b80579c132f313d50591df7507503be4b274161a229"
DATA = ROOT / "data/no5-ridge"
STUDIES = ROOT / "studies"
START = date(2023, 5, 1)
HISTORY = tuple(START - i * DAY for i in range(120, 0, -1))
DAYS = tuple(START + i * DAY for i in range(366))
METHODS = ("flat", "daily", "weekly", "blend", "ridge", "perfect")


@dataclass(frozen=True)
class Issue:
    ridge: Selection
    weight: str
    paths: tuple[Decision, ...]


def parse(day, raw):
    rows = json.loads(raw, parse_float=Decimal)
    starts = source_grid(day)
    values, corrected = [], False
    for t, r in zip(starts, rows, strict=True):
        if datetime.fromisoformat(r["time_start"]) != t:
            raise ValueError(f"wrong or missing interval at {t}")
        end = datetime.fromisoformat(r["time_end"])
        if end != t + HOUR:
            # As in the archived 2025 data, only accept two distinct autumn
            # starts with a common 03 CET end. Every start is checked above.
            if t != datetime(2023, 10, 29, 0, tzinfo=UTC) or end != t + 2 * HOUR:
                raise ValueError(f"invalid source interval at {t}")
            corrected = True
        values.append(exact(r["NOK_per_kWh"], 1000 * TICKS))
    return Profile(day, 1, tuple(values)), corrected


def panel(folder, dates, digest):
    manifest = json.loads(checked(folder / "manifest.json", digest))
    if sorted(manifest) != list(map(str, dates)):
        raise ValueError("unexpected snapshot dates")
    result, corrections, stamps = [], [], []
    for day in dates:
        item = manifest[str(day)]
        if item["url"] != source(day):
            raise ValueError("wrong price source")
        raw = checked(folder / f"{day}_NO5.json", item["sha256"])
        profile, repaired = parse(day, raw)
        if repaired:
            corrections.append(str(day))
        result.append(profile)
        stamps.append(datetime.fromisoformat(item["retrieved_at_utc"]))
    return tuple(result), corrections, stamps


def initial():
    rule = json.loads(checked(STUDIES / "no5-ridge-v1.json", RULE))
    if (
        rule["penalties"] != list(PENALTIES)
        or rule["policies"] != list(METHODS)
        or rule["test"] != [str(DAYS[0]), str(DAYS[-1])]
        or rule["history"] != [str(HISTORY[0]), str(HISTORY[-1])]
    ):
        raise ValueError("inconsistent frozen design")
    warm, corrections, stamps = panel(DATA / "history", HISTORY, rule["history_sha256"])
    if corrections:
        raise ValueError("unexpected warm-up correction")
    return warm, max(stamps)


def schedule(day, past):
    ridge = select(day, past)
    legacy = issue(day, past[-35:])
    case = market(ridge.forecast, PRIMARY)
    decisions = (*plan(PRIMARY, legacy), Decision("ridge", case, commit(case)[1]))
    return Issue(ridge, str(legacy.weight), decisions)


def powers(d):
    result = []
    for step in d.schedule.steps:
        if int(step.power_mw) != step.power_mw:
            raise ArithmeticError("expected integral hourly dispatch")
        result.append(int(step.power_mw))
    return result


def opening(warm):
    day = DAYS[0]
    locked = schedule(day, warm[-NEED:])
    for d in locked.paths[1:]:
        audit_dispatch(d.case, d.case, d.schedule, ticks_per_unit=TICKS)
    modules = (
        "ridge/model.py",
        "ridge/issue.py",
        "forecast.py",
        "prices.py",
        "walk_forward.py",
        "backtest.py",
        "experiment.py",
        "model.py",
        "solver.py",
        "verify.py",
        "dispatch_audit.py",
        "settlement.py",
        "hydrology/source.py",
    )
    return {
        "design_sha256": RULE,
        "model_sha256": {
            m: sha256((ROOT / "hydropower" / m).read_bytes()).hexdigest() for m in modules
        },
        "day": str(day),
        "latest_price": str(warm[-1].day),
        "penalty": locked.ridge.penalty,
        "losses": list(map(str, locked.ridge.losses)),
        "weight": locked.weight,
        "ridge_ticks": list(locked.ridge.forecast.ticks),
        "mw": {d.method: powers(d) for d in locked.paths},
    }


def save():
    if (DATA / "day-ahead").exists():
        raise FileExistsError("cannot issue first decision after retrieving test prices")
    warm, latest = initial()
    record = opening(warm)
    now = datetime.now(UTC)
    if now <= latest:
        raise ValueError("warm-up retrieval must precede receipt")
    record["saved_utc"] = now.isoformat(timespec="seconds")
    path = STUDIES / "no5-ridge-presaved.json"
    with path.open("x", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(record, indent=2) + "\n")
    return sha256(path.read_bytes()).hexdigest()
