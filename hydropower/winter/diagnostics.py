"""Score a distribution of forecast revisions against the next issued forecast."""

from collections import defaultdict
from datetime import date
from itertools import pairwise

from hydropower.forecast import DAY
from hydropower.water.model import END, POLICIES, N, values

SCORE_SCALE = N**3


def crps(members, observed):
    """Empirical CRPS in 1/N³ ticks. Members have N subunits per tick."""
    if len(members) != N or any(type(q) is not int for q in members) or type(observed) is not int:
        raise ValueError("expected 14 exact quotes and an integer observation")
    # For sorted prices, the i-th number has i smaller and N-1-i larger
    # partners. Subtract each unordered distance exactly once.
    spread = sum((2 * i + 1 - N) * v for i, v in enumerate(sorted(members)))
    return N * sum(abs(x - N * observed) for x in members) - spread


def inside(x, items):
    return int(min(items) <= x <= max(items))


def check_update(base, revised, paths):
    """Compare forecasts for the same delivery hours at two successive issue times."""
    if len(base) != 24 or len(revised) != 24 or len(paths) != N:
        raise ValueError("incomplete forecast update")
    sums = [sum(q) for q in paths]
    level_hit = inside(N * sum(revised), sums)
    hits = shapes = score = point = 0
    for x, y, col in zip(base, revised, zip(*paths, strict=True), strict=True):
        if sum(col) != x * N * N:
            raise ValueError("scenario mean differs from the point forecast")
        hits += inside(N * y, col)
        shapes += inside(
            N * (24 * y - sum(revised)), [24 * q - s for q, s in zip(col, sums, strict=True)]
        )
        score += crps(col, y)
        point += abs(x - y)
    return {
        "level_hit": level_hit,
        "hourly_hits": hits,
        "shape_hits": shapes,
        "crps_x2744": score,
        "point_ticks": point,
    }


def targets(row, first, revised):
    """Use the common opening, A(b) curve and next Blend. No settlement inputs."""
    a, b = int(row["closing_mwh"]), int(row["mean_target_mwh"])
    delta = 0
    if a != b:
        next_values = values(revised, END, backward=True)
        delta = first[a] - first[b] + next_values[a] - next_values[b]
    return {"scenario_target_mwh": a, "mean_target_mwh": b, "updated_delta_ticks": delta}


def analyze(window, records, calendar):
    days = list(map(str, calendar))
    issued, base, branches, today = (defaultdict(list) for _ in range(4))
    for r in records["hourly.csv"]:
        d = r["day"]
        issued[d].append(int(r["forecast_ticks"]))
        if r["tail_ticks"] != "":
            base[d].append(int(r["tail_ticks"]))
    for r in records["scenarios.csv"]:
        key = (r["day"], r["origin"])
        if len(branches[key]) != int(r["hour"]):
            raise ValueError("missing or shifted revision hour")
        branches[key].append(int(r["quote_x14"]))
    for r in records["curves.csv"]:
        if len(today[r["day"]]) != int(r["stock_mwh"]):
            raise ValueError("nonconsecutive stock grid")
        today[r["day"]].append(int(r["today_ticks"]))
    decisions = {r["day"]: r for r in records["daily.csv"] if r["policy"] == "scenario"}
    if (
        list(issued) != days
        or list(base) != days[:-1]
        or list(today) != days[:-1]
        or list(decisions) != days
        or len(branches) != N * (len(days) - 1)
    ):
        raise ValueError("incorrect update calendar")

    rows = []
    for d, next_day in pairwise(days):
        origins = [str(date.fromisoformat(d) - i * DAY) for i in reversed(range(N))]
        paths = [branches[d, t] for t in origins]
        if len(today[d]) != 33 or len(issued[d]) != 24:
            raise ValueError("missing water value or sale")
        rows.append(
            {
                "window": window,
                "day": d,
                **check_update(base[d], issued[next_day], paths),
                **targets(decisions[d], today[d], issued[next_day]),
            }
        )
    changed = [
        r["updated_delta_ticks"] for r in rows if r["scenario_target_mwh"] != r["mean_target_mwh"]
    ]
    totals = {r["policy"]: r for r in records["totals.csv"]}
    energy = 96 * len(days)
    if set(totals) != {*POLICIES, "perfect"} or any(
        int(r["mwh"]) != energy for r in totals.values()
    ):
        raise ValueError("unmatched water budgets")
    return rows, {
        "days": len(days),
        "hours": len(rows) * 24,
        "levels": sum(r["level_hit"] for r in rows),
        **{
            k: sum(r[k] for r in rows)
            for k in ("hourly_hits", "shape_hits", "crps_x2744", "point_ticks")
        },
        "changed": len(changed),
        "supported": sum(v > 0 for v in changed),
        "opposed": sum(v < 0 for v in changed),
        "tied": changed.count(0),
        "mwh": energy,
        **{p + "_ticks": int(r["cash_ticks"]) for p, r in totals.items()},
    }
