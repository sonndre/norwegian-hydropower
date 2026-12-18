"""Replay the frozen references and a fourth controller on its own inventory."""

import json
from datetime import datetime

from hydropower.hydrology.source import checked
from hydropower.transfer.opening import local_profiles
from hydropower.water.evaluate import settle_day, simulate
from hydropower.water.model import END, outlook, targets, values

from .model import alternative, scores
from .opening import DATA, DAYS, RECEIPT, prepare

OPENING = "1e2ff3b9b157c3cfc829c9d426ed50631ae161aad9ddbc3c0221519e2c29f96b"
PRICES = "1f616ab0c543022f919ca06577a23a463ecc400872a84b23c997cd52224fda16"


def sources():
    warm, record, prior = prepare()
    receipt = json.loads(checked(RECEIPT, OPENING))
    when = datetime.fromisoformat(receipt.pop("saved_utc"))
    if record != receipt:
        raise ValueError("opening decisions changed")
    if not prior < when:
        raise ValueError("history must precede the opening receipt")
    profiles, corrections, stamps = local_profiles(DATA / "day-ahead", DAYS, PRICES)
    if corrections or not when < min(stamps) or any(len(p.ticks) != 24 for p in profiles):
        raise ValueError("unexpected NO3 interval or receipt chronology")
    return warm, profiles, receipt


def periods(original, mixed):
    """Split the two paths every time the midnight stocks coincide."""
    matched = []
    start = 0
    energy = delta = 0
    stocks = [END, END]
    for i, (day, left, right) in enumerate(zip(DAYS, original, mixed, strict=True)):
        for j, row in enumerate((left, right)):
            if row["day"] != str(day) or row["opening_mwh"] != stocks[j]:
                raise ValueError("out-of-order or discontinuous storage")
            stocks[j] += 96 - row["mwh"]
            if stocks[j] != row["closing_mwh"] or not 0 <= stocks[j] <= 32:
                raise ArithmeticError("invalid water balance")
        energy += left["mwh"]
        delta += left["cash_ticks"] - right["cash_ticks"]
        if stocks[0] == stocks[1]:
            matched.append(
                {
                    "left": "scenario",
                    "right": "shuffled",
                    "start": str(DAYS[start]),
                    "end": str(day),
                    "days": i - start + 1,
                    "mwh_each": energy,
                    "difference_ticks": delta,
                }
            )
            start = i + 1
            energy = delta = 0
    if stocks != [END, END] or sum(r["mwh_each"] for r in matched) != 96 * len(DAYS):
        raise ArithmeticError("unequal final budgets")
    return matched


def score_update(f, paths, today, a, b, observed):
    """Evaluate alternative targets from the same stock after the next issue."""
    tomorrow = values(observed.ticks, END, backward=True)
    return {
        "day": str(f.today.day),
        **scores(f, paths, observed),
        "scenario_target_mwh": a,
        "shuffled_target_mwh": b,
        "updated_delta_ticks": today[a] - today[b] + tomorrow[a] - tomorrow[b],
    }


def evaluate():
    warm, delivery, receipt = sources()
    records = simulate(warm, delivery, receipt, days=DAYS)
    scenario = [r for r in records["daily.csv"] if r["policy"] == "scenario"]
    mixed, dispatch, updates = [], [], []
    pending = None
    stock = END
    for i, day in enumerate(DAYS):
        f = outlook(day, warm, final=day == DAYS[-1])
        paths, curves, plan = alternative(f, stock)
        if not i and list(plan.mw) != receipt["shuffled_mw"]:
            raise ValueError("shuffled opening changed")
        if pending is not None:
            updates.append(score_update(*pending, f.today))
        if curves is not None:
            # A different opening would confound the effect of changing the paths.
            today = values(f.today.ticks, scenario[i]["opening_mwh"], backward=False)
            b = targets(today, curves, "scenario")[0]
            pending = f, paths, today, scenario[i]["closing_mwh"], b

        # Only the committed MW enter the physical and financial replay.
        actual = delivery[i]
        mixed.extend(settle_day(f, {"shuffled": plan}, curves, actual))
        dispatch.extend(
            {"day": str(day), "start_utc": t.start.isoformat(), "shuffled_mw": g}
            for t, g in zip(plan.case.intervals, plan.mw, strict=True)
        )
        stock = plan.closing
        warm = (*warm[1:], actual)
    records["dispatch.csv"] = dispatch
    records["shuffled.csv"] = mixed
    records["scores.csv"] = updates
    records["matched.csv"] = periods(scenario, mixed)
    return records
