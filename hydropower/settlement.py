"""Reprice fixed summer 2024 NO5 deliveries. All cash is in 1/100000 of a euro."""

import csv
import json
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, localcontext
from fractions import Fraction
from pathlib import Path

from .hydrology.source import checked
from .prices import HOUR, OSLO, load_prices, source_grid
from .verify import VerificationError

ROOT = Path(__file__).resolve().parents[1]
DESIGN = "694699beab4259db2987055ce638923ad55c155116c61ec029f15938f867d8ae"
MANIFEST = "584789506efa39925b1880a26f24e2ce02c9eb798c73c22886c68b2210c2a677"
DAYS = tuple(date(2024, 7, 1) + timedelta(days=i) for i in range(62))
POLICIES = ("mean", "robust")
SCALE = 100_000
VOLUME_FEE = 21  # euro cents per generated MWh
IMBALANCE_FEE = 115  # euro cents per absolute net MWh
COLUMNS = (
    "promised_kwh",
    "delivered_kwh",
    "sale_units",
    "balance_units",
    "volume_fee_units",
    "imbalance_fee_units",
    "spot_units",
    "cost_units",
    "cash_units",
)


def exact(value, scale):
    """Reject nulls, booleans, nonfinite values and price precision loss."""
    if type(value) not in (int, Decimal) or not Decimal(value).is_finite():
        raise VerificationError("expected a finite numeric price")
    scaled = Fraction(value) * scale
    if scaled.denominator != 1:
        raise VerificationError("price precision exceeds settlement grid")
    return scaled.numerator


def spot_prices(folder, digest):
    """Use the original EUR field from the pinned day-ahead archive, never undo FX."""
    checked(folder / "manifest.json", digest)
    grid = load_prices(folder, dates=DAYS)
    result = {}
    for day, slots in grid.items():
        raw = (folder / f"{day}_NO5.json").read_bytes()
        rows = json.loads(raw, parse_float=Decimal)
        for row in rows:
            start = datetime.fromisoformat(row["time_start"]).astimezone(UTC)
            result[start] = exact(row["EUR_per_kWh"], 100_000)
        if any(slot.start not in result for slot in slots):
            raise VerificationError("shifted day-ahead price")
    return result


def quarter_prices(rows, starts, spot):
    """Reduce four equal 2024 Norwegian prices to one hourly rate, never average."""
    if len(rows) != 4 * len(starts):
        raise VerificationError("expected four eSett rows per hour")
    pairs = {}
    for i, start in enumerate(starts):
        local = start.astimezone(OSLO)
        da = spot[start]
        prices = set()
        for j in range(4):
            row = rows[4 * i + j]
            t = start + j * HOUR / 4
            if (
                row["mba"] != "NO5"
                or row["timestampUTC"] != t.strftime("%Y-%m-%dT%H:%M:%SZ")
                or row["timestamp"] != t.astimezone(OSLO).strftime("%Y-%m-%dT%H:%M:%S")
            ):
                raise VerificationError(f"wrong area or time at {t}")
            price = exact(row["imblPurchasePrice"], 100)
            if price != exact(row["imblSalesPrice"], 100):
                raise VerificationError(f"single-price identity failed at {t}")
            if price - da != exact(row["imblSpotDifferencePrice"], 100):
                raise VerificationError(f"day-ahead spread mismatch at {t}")
            prices.add(price)
        if len(prices) != 1:
            raise VerificationError("quarter prices differ within a 2024 hour")
        pairs[(str(local.date()), local.hour)] = (da, prices.pop())
    return pairs


def rates(rules, root=ROOT):
    spot = spot_prices(root / "data/no5-joint/delivery", rules["delivery_manifest_sha256"])
    folder = root / "data/no5-settlement"
    manifest = json.loads(checked(folder / "manifest.json", MANIFEST))
    if set(manifest) != {"2024-07.json", "2024-08.json"}:
        raise VerificationError("unexpected settlement sources")
    result = {}
    for name, record in sorted(manifest.items()):
        starts = [t for d in DAYS if d.strftime("%Y-%m.json") == name for t in source_grid(d)]
        a, b = (t.strftime("%Y-%m-%dT%H:%M:%S.000Z") for t in (starts[0], starts[-1] + HOUR))
        if record["url"] != f"{rules['source']}?start={a}&end={b}&mba={rules['eic']}":
            raise VerificationError("wrong settlement delivery window")
        rows = json.loads(checked(folder / name, record["sha256"]), parse_float=Decimal)
        result.update(quarter_prices(rows, starts, spot))
    if len(result) != 1488 or len(spot) != 1488:
        raise VerificationError("expected 1488 matched summer hours")
    return result


def value(promised, delivered, spot, imbalance):
    """One net hour, kWh and euro cents per MWh. Positive cash goes to the producer."""
    if any(type(x) is not int for x in (promised, delivered, spot, imbalance)):
        raise ValueError("settlement quantities and prices must use integer units")
    if not 0 <= delivered <= promised <= 10000:
        raise ValueError("outside the short-only model")
    missing = promised - delivered
    sale = promised * spot
    balance = -missing * imbalance
    volume = delivered * VOLUME_FEE
    fee = missing * IMBALANCE_FEE
    cost = missing * (imbalance - spot + IMBALANCE_FEE)
    cash = sale + balance - volume - fee
    if cash != delivered * spot - cost - volume:
        raise VerificationError("contract and physical cash differ")
    return {
        "promised_kwh": promised,
        "delivered_kwh": delivered,
        "spot_cents": spot,
        "imbalance_cents": imbalance,
        "sale_units": sale,
        "balance_units": balance,
        "volume_fee_units": volume,
        "imbalance_fee_units": fee,
        "spot_units": delivered * spot,
        "cost_units": cost,
        "cash_units": cash,
    }


def replay(root=ROOT):
    rules = json.loads(checked(root / "studies/no5-settlement-v1.json", DESIGN))
    pairs = rates(rules, root)
    raw = checked(root / "results/joint/hourly.csv", rules["ledger_sha256"])
    records = csv.DictReader(raw.decode("utf-8").splitlines())
    wanted = {(str(day), hour, policy) for day in DAYS for hour in range(24) for policy in POLICIES}
    rows = []
    for r in records:
        day, hour, policy = r["day"], int(r["hour"]), r["policy"]
        if (day, hour, policy) not in wanted:
            raise VerificationError("unexpected or duplicate promise")
        wanted.remove((day, hour, policy))
        promised, generated = int(r["promised_kwh"]), int(r["delivered_kwh"])
        if promised - generated != int(r["unserved_kwh"]):
            raise VerificationError("imbalance inconsistent with recorded delivery")
        rows.append(
            {
                "day": day,
                "hour": hour,
                "policy": policy,
                **value(promised, generated, *pairs[(day, hour)]),
            }
        )
    if wanted:
        raise VerificationError("missing promises")
    return rows


def aggregate(rows, period=None):
    """Sum signed cash components without rounding periods or individual items."""
    if period not in ("day", "month", None):
        raise ValueError("expected day, month or overall")
    groups = defaultdict(list)
    for row in rows:
        label = row["day"][:7] if period == "month" else row["day"] if period else ""
        groups[label, row["policy"]].append(row)
    return [
        {
            **({period: label} if period else {}),
            "policy": policy,
            **{key: sum(r[key] for r in part) for key in COLUMNS},
        }
        for (label, policy), part in sorted(groups.items())
    ]


def tail(costs):
    """Exact average of the highest 5% of equally weighted daily costs, including ties."""
    if not costs:
        raise ValueError("empty cost sample")
    ordered = sorted(costs, reverse=True)
    count, residual = divmod(len(ordered), 20)
    return Fraction(20 * sum(ordered[:count]) + residual * ordered[count], len(ordered))


def summarize(daily):
    totals = aggregate(daily)
    for t in totals:
        dates = [d for d in daily if d["policy"] == t["policy"]]
        worst = max(dates, key=lambda r: r["cost_units"])
        risk = tail([d["cost_units"] for d in dates]) / SCALE
        with localcontext() as ctx:
            ctx.prec = 40
            t.update(
                worst_day=worst["day"],
                worst_units=worst["cost_units"],
                tail_eur=f"{Decimal(risk.numerator) / risk.denominator:.6f}",
            )
    return totals
