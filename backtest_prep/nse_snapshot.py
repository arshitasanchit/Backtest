import csv
from datetime import datetime
from pathlib import Path

from .models import ChainSnapshot, Quote


SNAPSHOT_CSV_FIELDS = [
    "timestamp",
    "underlying",
    "expiry",
    "spot",
    "forward",
    "strike",
    "option_type",
    "bid",
    "ask",
    "last",
    "oi",
    "volume",
    "delta",
    "iv",
]


def _rows(payload):
    if isinstance(payload, list):
        rows = payload
    elif isinstance(payload, dict):
        rows = payload.get("rows")
        if rows is None:
            data = payload.get("data")
            if isinstance(data, list):
                rows = data
            elif isinstance(data, dict):
                rows = data.get("data", data.get("rows"))
        if rows is None:
            records = payload.get("records")
            if isinstance(records, dict):
                rows = records.get("data")
    else:
        rows = None
    if not isinstance(rows, list) or not rows:
        raise ValueError("NSE option-chain payload must contain a non-empty rows list")
    return rows


def _flat_row(row):
    if not isinstance(row, dict):
        raise ValueError("each option-chain row must be an object")
    mapped = dict(row)
    if "strike" not in mapped and "strikePrice" in row:
        mapped["strike"] = row["strikePrice"]
    if "expiry" not in mapped and "expiryDates" in row:
        mapped["expiry"] = row["expiryDates"]
    fields = {
        "Bid": "buyPrice1",
        "Ask": "sellPrice1",
        "Last": "lastPrice",
        "OI": "openInterest",
        "Volume": "totalTradedVolume",
        "IV": "impliedVolatility",
        "Underlying": "underlyingValue",
    }
    for prefix, side_name in (("call", "CE"), ("put", "PE")):
        side = row.get(side_name)
        if not isinstance(side, dict):
            continue
        for suffix, source in fields.items():
            target = f"{prefix}{suffix}"
            if target not in mapped:
                mapped[target] = side.get(source)
    return mapped


def _timestamp(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("timestamp is required")
    text = value.strip().replace("T", " ")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(text, fmt).strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            pass
    raise ValueError("timestamp must use YYYY-MM-DD HH:MM[:SS] in IST")


def _expiry(value):
    if value is None or not str(value).strip():
        raise ValueError("expiry is required")
    text = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d-%b-%Y"):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            pass
    raise ValueError(f"unsupported expiry format: {value}")


def _number(value, field):
    if value is None or value == "":
        return 0.0
    try:
        number = float(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{field} must be numeric") from error
    if number < 0:
        raise ValueError(f"{field} cannot be negative")
    return number


def _price(value, field):
    if value is None or value == "":
        return None
    number = _number(value, field)
    return number if number > 0 else None


def _optional_number(value, field):
    if value is None or value == "":
        return None
    return _number(value, field)


def _quote(row, prefix, option_type, timestamp, underlying, expiry, strike):
    bid = _price(row.get(f"{prefix}Bid"), f"{prefix}Bid")
    ask = _price(row.get(f"{prefix}Ask"), f"{prefix}Ask")
    last = _price(row.get(f"{prefix}Last"), f"{prefix}Last")
    oi = _number(row.get(f"{prefix}OI"), f"{prefix}OI")
    if bid is not None and ask is not None:
        pass
    else:
        bid = None
        ask = None
        if last is None:
            if oi > 0:
                raise ValueError(f"{option_type} {strike} has OI but no executable price")
            return None
    volume_value = _number(row.get(f"{prefix}Volume"), f"{prefix}Volume")
    if not volume_value.is_integer():
        raise ValueError(f"{prefix}Volume must be an integer")
    return Quote(
        timestamp=timestamp,
        underlying=underlying,
        expiry=expiry,
        strike=strike,
        option_type=option_type,
        bid=bid,
        ask=ask,
        last=last,
        oi=oi,
        volume=int(volume_value),
        iv=_optional_number(row.get(f"{prefix}IV"), f"{prefix}IV"),
    )


def snapshot_from_nse_option_chain(
    payload,
    timestamp,
    underlying="NIFTY",
    expiry=None,
    spot=None,
    forward=None,
):
    rows = [_flat_row(row) for row in _rows(payload)]
    timestamp = _timestamp(timestamp)
    underlying = str(underlying).strip().upper()
    if not underlying:
        raise ValueError("underlying is required")
    row_expiries = {_expiry(row.get("expiry")) for row in rows}
    if expiry is None:
        if len(row_expiries) != 1:
            raise ValueError("payload must contain exactly one expiry or --expiry must be supplied")
        expiry = row_expiries.pop()
    else:
        expiry = _expiry(expiry)
        if row_expiries != {expiry}:
            raise ValueError("payload expiry does not match requested expiry")
    underlying_values = set()
    for row in rows:
        for field in ("callUnderlying", "putUnderlying"):
            value = _price(row.get(field), field)
            if value is not None:
                underlying_values.add(value)
    if len(underlying_values) > 1:
        raise ValueError("inconsistent underlying values in option-chain rows")
    if spot is None:
        if len(underlying_values) != 1:
            raise ValueError("spot is required when option-chain underlying values are missing")
        spot = underlying_values.pop()
    else:
        spot = float(spot)
        if spot <= 0:
            raise ValueError("spot must be positive")
    if forward is not None:
        forward = float(forward)
        if forward <= 0:
            raise ValueError("forward must be positive")
    quotes = []
    for row in rows:
        try:
            strike = float(row["strike"])
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError("each option-chain row must have a numeric strike") from error
        if strike <= 0:
            raise ValueError("strike must be positive")
        for prefix, option_type in (("call", "CE"), ("put", "PE")):
            quote = _quote(row, prefix, option_type, timestamp, underlying, expiry, strike)
            if quote is not None:
                quotes.append(quote)
    if not quotes:
        raise ValueError("no executable option quotes found")
    quotes.sort(key=lambda quote: (quote.strike, quote.option_type))
    return ChainSnapshot(timestamp, underlying, expiry, spot, tuple(quotes), forward=forward)


def write_snapshot_csv(snapshot, path):
    with Path(path).open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=SNAPSHOT_CSV_FIELDS)
        writer.writeheader()
        for quote in snapshot.quotes:
            writer.writerow({
                "timestamp": snapshot.timestamp,
                "underlying": snapshot.underlying,
                "expiry": snapshot.expiry,
                "spot": snapshot.spot,
                "forward": snapshot.forward if snapshot.forward is not None else "",
                "strike": quote.strike,
                "option_type": quote.option_type,
                "bid": quote.bid if quote.bid is not None else "",
                "ask": quote.ask if quote.ask is not None else "",
                "last": quote.last if quote.last is not None else "",
                "oi": quote.oi,
                "volume": quote.volume,
                "delta": quote.delta if quote.delta is not None else "",
                "iv": quote.iv if quote.iv is not None else "",
            })
