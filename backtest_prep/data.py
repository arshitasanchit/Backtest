import csv
from collections import defaultdict
from pathlib import Path

from .models import ChainSnapshot, Quote, Trade


QUOTE_FIELDS = {
    "timestamp",
    "underlying",
    "expiry",
    "spot",
    "strike",
    "option_type",
    "bid",
    "ask",
    "last",
    "oi",
    "volume",
    "delta",
}
TRADE_FIELDS = {
    "strategy",
    "entry_time",
    "exit_time",
    "symbol",
    "quantity",
    "gross_pnl",
    "fees",
}


def _number(row: dict, field: str, default=None):
    value = row.get(field)
    if value in {None, ""}:
        return default
    return float(value)


def _integer(row: dict, field: str, default=0):
    value = row.get(field)
    if value in {None, ""}:
        return default
    return int(float(value))


def load_snapshots_csv(path: str | Path) -> list[ChainSnapshot]:
    grouped = defaultdict(list)
    with Path(path).open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        missing = QUOTE_FIELDS - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"missing quote fields: {sorted(missing)}")
        for row in reader:
            quote = Quote(
                timestamp=row["timestamp"],
                underlying=row["underlying"],
                expiry=row["expiry"],
                strike=float(row["strike"]),
                option_type=row["option_type"].upper(),
                bid=_number(row, "bid"),
                ask=_number(row, "ask"),
                last=_number(row, "last"),
                oi=_number(row, "oi", 0),
                volume=_integer(row, "volume"),
                delta=_number(row, "delta"),
                iv=_number(row, "iv"),
            )
            grouped[(row["timestamp"], row["underlying"], row["expiry"])].append(
                (float(row["spot"]), _number(row, "forward"), quote)
            )
    snapshots = []
    for (timestamp, underlying, expiry), rows in grouped.items():
        spots = {spot for spot, _, _ in rows}
        if len(spots) != 1:
            raise ValueError(f"inconsistent spot values for {timestamp}")
        forward_values = [forward for _, forward, _ in rows]
        if any(value is None for value in forward_values) and any(value is not None for value in forward_values):
            raise ValueError(f"inconsistent forward values for {timestamp}")
        forwards = {value for value in forward_values if value is not None}
        if len(forwards) > 1:
            raise ValueError(f"inconsistent forward values for {timestamp}")
        snapshots.append(
            ChainSnapshot(
                timestamp=timestamp,
                underlying=underlying,
                expiry=expiry,
                spot=spots.pop(),
                quotes=tuple(quote for _, _, quote in rows),
                forward=forwards.pop() if forwards else None,
            )
        )
    return sorted(snapshots, key=lambda snapshot: snapshot.timestamp)


def load_trades_csv(path: str | Path) -> list[Trade]:
    trades = []
    with Path(path).open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        missing = TRADE_FIELDS - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"missing trade fields: {sorted(missing)}")
        for row in reader:
            trades.append(
                Trade(
                    strategy=row["strategy"],
                    entry_time=row["entry_time"],
                    exit_time=row["exit_time"],
                    symbol=row["symbol"],
                    quantity=_integer(row, "quantity"),
                    gross_pnl=float(row["gross_pnl"]),
                    fees=_number(row, "fees", 0.0),
                )
            )
    return trades
