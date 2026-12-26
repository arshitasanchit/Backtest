from collections import defaultdict
from datetime import datetime
from math import isfinite
from pathlib import Path

from .greeks import attach_estimated_deltas
from .models import ChainSnapshot, Quote


MONTHS = {name: number for number, name in enumerate(("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"), 1)}


def _finite(value):
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if isfinite(number) else None


def _timestamp(value: str) -> str:
    return datetime.strptime(str(value), "%Y%m%d%H%M").strftime("%Y-%m-%d %H:%M:%S")


def _expiry(value: str) -> str:
    day, month, year = str(value).split("-")
    return f"{int(year):04d}-{MONTHS[month]:02d}-{int(day):02d}"


def iter_chiraga_timestamp_groups(path: str | Path, estimate_deltas: bool = False, risk_free_rate: float = 0.065):
    import pyarrow.parquet as pq

    rows = pq.read_table(path).to_pylist()
    grouped = defaultdict(dict)
    spots = {}
    for row in rows:
        timestamp = _timestamp(row["timestamp"])
        expiry = _expiry(row["expiry"])
        key = (timestamp, expiry, float(row["strike"]), row["option_type"])
        quote = Quote(
            timestamp=timestamp,
            underlying="NIFTY" if row["symbol"] == "NIFTY50" else row["symbol"],
            expiry=expiry,
            strike=float(row["strike"]),
            option_type=row["option_type"],
            last=_finite(row["ltp"]),
            oi=int(_finite(row["oi"]) or 0),
            volume=int(_finite(row["volume"]) or 0),
            delta=_finite(row.get("delta")),
            iv=_finite(row.get("iv")),
        )
        grouped[(timestamp, expiry)][key] = quote
        spots[(timestamp, expiry)] = float(row["spot"])
    timestamps = sorted({key[0] for key in grouped})
    for timestamp in timestamps:
        snapshots = []
        for (group_timestamp, expiry), quotes in sorted(grouped.items()):
            if group_timestamp != timestamp:
                continue
            snapshot = ChainSnapshot(
                timestamp=timestamp,
                underlying=next(iter(quotes.values())).underlying,
                expiry=expiry,
                spot=spots[(timestamp, expiry)],
                quotes=tuple(sorted(quotes.values(), key=lambda quote: (quote.strike, quote.option_type))),
            )
            if estimate_deltas:
                snapshot = attach_estimated_deltas(snapshot, risk_free_rate)
            snapshots.append(snapshot)
        yield timestamp, snapshots


def load_chiraga_snapshots(paths, estimate_deltas: bool = False, risk_free_rate: float = 0.065) -> list[ChainSnapshot]:
    snapshots = []
    for path in paths:
        for _, group in iter_chiraga_timestamp_groups(path, estimate_deltas, risk_free_rate):
            snapshots.extend(group)
    return sorted(snapshots, key=lambda snapshot: (snapshot.timestamp, snapshot.expiry))
