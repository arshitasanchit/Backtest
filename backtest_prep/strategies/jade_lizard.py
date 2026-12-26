from dataclasses import dataclass, replace
from datetime import date

from ..greeks import black_scholes_delta
from ..models import ChainSnapshot, Trade
from .common import EntryLeg, EntrySelection, settle_selection


@dataclass(frozen=True)
class JadeParameters:
    max_days_to_expiry: int = 14
    put_delta: float = 0.20
    call_delta: float = 0.30
    min_call_width: float = 100
    max_call_width: float = 300
    target_pct: float = 0.50
    stop_x_credit: float = 2.0
    exit_dte: int = 2
    exit_time: str = "15:15"


def _days_to_expiry(snapshot: ChainSnapshot) -> int:
    entry_date = date.fromisoformat(snapshot.timestamp[:10])
    expiry_date = date.fromisoformat(snapshot.expiry)
    return (expiry_date - entry_date).days


def _closest_quote(quotes, delta: float, absolute: bool = False):
    candidates = [quote for quote in quotes if quote.delta is not None]
    if not candidates:
        return None
    if absolute:
        return min(candidates, key=lambda quote: (abs(abs(quote.delta) - delta), quote.strike))
    return min(candidates, key=lambda quote: (abs(quote.delta - delta), quote.strike))


def _with_estimated_deltas(snapshot: ChainSnapshot, quotes):
    enriched = []
    for quote in quotes:
        if quote.delta is None and quote.iv is not None:
            delta = black_scholes_delta(
                snapshot.spot,
                quote.strike,
                snapshot.expiry,
                snapshot.timestamp,
                quote.iv,
                quote.option_type,
            )
            if delta is not None:
                quote = replace(quote, delta=delta)
        enriched.append(quote)
    return enriched


def select_jade_lizard(
    snapshot: ChainSnapshot,
    lot_size: int,
    parameters: JadeParameters = JadeParameters(),
) -> EntrySelection | None:
    days_to_expiry = _days_to_expiry(snapshot)
    if days_to_expiry < 0 or days_to_expiry > parameters.max_days_to_expiry:
        return None
    puts = _with_estimated_deltas(snapshot, [quote for quote in snapshot.quotes if quote.option_type == "PE"])
    calls = _with_estimated_deltas(snapshot, [quote for quote in snapshot.quotes if quote.option_type == "CE"])
    short_put = _closest_quote(puts, parameters.put_delta, absolute=True)
    short_call = _closest_quote(calls, parameters.call_delta)
    if short_put is None or short_call is None:
        return None
    candidates = []
    for long_call in calls:
        if long_call.strike <= short_call.strike:
            continue
        width = long_call.strike - short_call.strike
        if not parameters.min_call_width <= width <= parameters.max_call_width:
            continue
        credit = short_put.mid + short_call.mid - long_call.mid
        if credit >= width:
            candidates.append((width, long_call.strike, long_call, credit))
    if not candidates:
        return None
    _, _, long_call, credit = min(candidates, key=lambda item: (item[0], item[1]))
    legs = (
        EntryLeg("short_put", short_put, lot_size),
        EntryLeg("short_call", short_call, lot_size),
        EntryLeg("long_call", long_call, lot_size),
    )
    return EntrySelection(
        legs=legs,
        metadata={
            "entry_time": snapshot.timestamp,
            "symbol": snapshot.underlying,
            "days_to_expiry": days_to_expiry,
            "credit": credit,
            "call_width": long_call.strike - short_call.strike,
            "target_pct": parameters.target_pct,
            "stop_x_credit": parameters.stop_x_credit,
            "exit_dte": parameters.exit_dte,
            "exit_time": parameters.exit_time,
            "risk": "open_ended_option_selling_margin",
        },
    )


def settle_jade_lizard(selection: EntrySelection, exit_snapshot: ChainSnapshot, fees: float = 0.0) -> Trade:
    return settle_selection(selection, exit_snapshot, "jade_lizard", fees)
