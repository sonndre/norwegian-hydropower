"""Replay each decision from its own opening and price only implemented MWh."""

import json
from datetime import datetime

from hydropower.carry import PLANT, optimum
from hydropower.dispatch_audit import audit_dispatch
from hydropower.forecast import DAY, TICKS
from hydropower.hydrology.source import checked
from hydropower.model import Case
from hydropower.transfer.opening import local_profiles
from hydropower.verify import settle
from hydropower.walk_forward import PRIMARY, market

from .model import END, POLICIES, SCALE, STOCKS, N, plan, targets
from .receipt import DATA, DAYS, RECEIPT, first, history

OPENING = "40ab3612e92f353f18a890aaf2fe42c45ace1b53094b6751ffff2525653aa36a"
PRICES = "6541ee6787f8f71a977d50ea5a48b6428ee775901da652943d19513e3bf01bd5"
PAIRS = (("scenario", "fixed"), ("scenario", "mean"), ("mean", "fixed"))


def sources():
    warm, latest = history()
    receipt = json.loads(checked(RECEIPT, OPENING))
    saved = datetime.fromisoformat(receipt.pop("saved_utc"))
    if first(warm) != receipt:
        raise ValueError("decision code or opening schedules changed")
    delivery, corrections, stamps = local_profiles(DATA, DAYS, PRICES)
    if corrections or not latest < saved < min(stamps):
        raise ValueError("unexpected source correction or receipt chronology")
    return warm, delivery, receipt


def settle_day(f, choices, curves, actual):
    if actual.day != f.today.day or actual.frequency != 1:
        raise ValueError("wrong delivery day or frequency")
    truth = market(actual, PRIMARY)
    rows = []
    for p, decision in choices.items():
        closing = decision.closing
        prices = Case(decision.case.plant, truth.intervals, truth.currency)
        realized = settle(decision.case, decision.schedule, prices)
        audit = audit_dispatch(decision.case, prices, realized, ticks_per_unit=TICKS)
        low, high = round(audit.low * TICKS), round(audit.high * TICKS)
        cash = sum(q * g for q, g in zip(actual.ticks, decision.mw, strict=True))
        if not low <= cash <= high or abs(cash / TICKS - realized.objective) > 1e-6:
            raise ArithmeticError("settled revenue disagrees with independent replay")
        mean_target = gain = ""
        if p == "scenario" and curves is not None:
            mean_target = targets(decision.curve, curves, "mean")[0]
            gain = (
                SCALE * (decision.curve[closing] - decision.curve[mean_target])
                + curves.expected[closing]
                - curves.expected[mean_target]
            )
            if gain < 0:
                raise ArithmeticError("mean target was feasible")
        rows.append(
            {
                "day": str(actual.day),
                "policy": p,
                "weight": str(f.weight),
                "opening_mwh": decision.opening,
                "closing_mwh": closing,
                "last_optimal_mwh": decision.optima[-1],
                "mwh": sum(decision.mw),
                "forecast_cash_ticks": decision.curve[closing],
                "cash_ticks": cash,
                "low_ticks": low,
                "high_ticks": high,
                "mean_target_mwh": mean_target,
                "planning_gain_x196": gain,
            }
        )
    return rows


def matched(daily, days=DAYS):
    """Cut only when the compared policies hold identical water."""
    ledger = {(r["day"], r["policy"]): r for r in daily}
    if len(ledger) != len(daily) or ledger.keys() != {(str(d), p) for d in days for p in POLICIES}:
        raise ValueError("incomplete or duplicated daily decisions")
    result = []
    for a, b in PAIRS:
        start = days[0]
        stock = {a: END, b: END}
        energy = {a: 0, b: 0}
        delta = 0
        for day in days:
            for p in (a, b):
                r = ledger[str(day), p]
                if r["opening_mwh"] != stock[p] or r["mwh"] != 96 + stock[p] - r["closing_mwh"]:
                    raise ArithmeticError("physical carryover mismatch")
                stock[p] = r["closing_mwh"]
                energy[p] += r["mwh"]
            delta += ledger[str(day), a]["cash_ticks"] - ledger[str(day), b]["cash_ticks"]
            if stock[a] == stock[b]:
                if energy[a] != energy[b]:
                    raise ArithmeticError("unequal energy on matched period")
                result.append(
                    {
                        "left": a,
                        "right": b,
                        "start": str(start),
                        "end": str(day),
                        "days": (day - start).days + 1,
                        "mwh_each": energy[a],
                        "difference_ticks": delta,
                    }
                )
                start = day + DAY
                energy = {a: 0, b: 0}
                delta = 0
        if stock != {a: END, b: END}:
            raise ArithmeticError("unequal final budgets")
    return result


def simulate(warm, delivery, receipt, *, days=DAYS):
    if len(delivery) != len(days) or not days or days[0] != warm[-1].day + DAY:
        raise ValueError("expected the full registered delivery period")
    past = warm
    stocks = dict.fromkeys(POLICIES, END)
    daily, hourly, curves, scenarios = [], [], [], []
    for i, day in enumerate(days):
        f, tail, choices = plan(day, past, stocks, final=day == days[-1])
        if not i and {p: list(d.mw) for p, d in choices.items()} != receipt["mw"]:
            raise ValueError("first commitment changed")
        if tail is not None:
            for b in STOCKS:
                curves.append(
                    {
                        "day": str(day),
                        "stock_mwh": b,
                        "today_ticks": choices["scenario"].curve[b],
                        "mean_ticks": tail.mean[b],
                        "expected_x196": tail.expected[b],
                    }
                )
            for j, quotes in enumerate(f.quotes):
                origin = day - (N - 1 - j) * DAY
                scenarios.extend(
                    {"day": str(day), "origin": str(origin), "hour": h, "quote_x14": q}
                    for h, q in enumerate(quotes)
                )

        # Only after all three schedules are fixed do we reveal this day's prices.
        actual = delivery[i]
        daily.extend(settle_day(f, choices, tail, actual))
        for h, t in enumerate(choices["scenario"].case.intervals):
            hourly.append(
                {
                    "day": str(day),
                    "start_utc": t.start.isoformat(),
                    "forecast_ticks": f.today.ticks[h],
                    "tail_ticks": f.tomorrow.ticks[h] if f.tomorrow else "",
                    "actual_ticks": actual.ticks[h],
                    **{p + "_mw": choices[p].mw[h] for p in POLICIES},
                }
            )
        stocks = {p: c.closing for p, c in choices.items()}
        past = (*past[1:], actual)

    # Hindsight has a single opening and final stock for the entire study.
    whole = Case(PLANT, tuple(t for p in delivery for t in market(p, PRIMARY).intervals))
    best = optimum(whole)
    for r, step in zip(hourly, best.steps, strict=True):
        if int(step.power_mw) != step.power_mw:
            raise ArithmeticError("unexpected fractional hindsight dispatch")
        r["perfect_mw"] = int(step.power_mw)
    upper = sum(r["actual_ticks"] * r["perfect_mw"] for r in hourly)
    totals = []
    for p in POLICIES:
        rows = [r for r in daily if r["policy"] == p]
        row = {
            "policy": p,
            **{
                k: sum(r[k] for r in rows) for k in ("mwh", "cash_ticks", "low_ticks", "high_ticks")
            },
        }
        if row["high_ticks"] > upper or row["mwh"] != 96 * len(days):
            raise ArithmeticError("hindsight or energy bound failed")
        totals.append(row)
    totals.append(
        {
            "policy": "perfect",
            "mwh": sum(r["perfect_mw"] for r in hourly),
            "cash_ticks": upper,
            "low_ticks": upper,
            "high_ticks": upper,
        }
    )
    return {
        "hourly.csv": hourly,
        "daily.csv": daily,
        "scenarios.csv": scenarios,
        "curves.csv": curves,
        "totals.csv": totals,
        "periods.csv": matched(daily, days),
    }
