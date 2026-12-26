from datetime import date

from ..models import ChainSnapshot, Trade
from .common import EntryLeg, EntrySelection, settle_selection


def _unique_strikes(snapshot: ChainSnapshot) -> list[float]:
    return sorted({quote.strike for quote in snapshot.quotes})


def calculate_max_pain(snapshot: ChainSnapshot) -> float:
    strikes = _unique_strikes(snapshot)
    atm_strike = min(strikes, key=lambda strike: (abs(strike - snapshot.spot), strike))
    atm_index = strikes.index(atm_strike)
    window = strikes[max(0, atm_index - 12) : atm_index + 13]
    window_quotes = [quote for quote in snapshot.quotes if quote.strike in window]
    pain_by_strike = []
    for candidate in window:
        pain = 0.0
        for quote in window_quotes:
            if quote.option_type == "CE":
                pain += quote.oi * max(candidate - quote.strike, 0)
            else:
                pain += quote.oi * max(quote.strike - candidate, 0)
        pain_by_strike.append((pain, candidate))
    return min(pain_by_strike, key=lambda item: (item[0], item[1]))[1]


def _entry_window(snapshot: ChainSnapshot, allow_late_entry: bool = False) -> bool:
    entry_date = date.fromisoformat(snapshot.timestamp[:10])
    expiry_date = date.fromisoformat(snapshot.expiry)
    days_to_expiry = (expiry_date - entry_date).days
    if allow_late_entry:
        time_matches = "15:00" <= snapshot.timestamp[11:16] <= "15:30"
    else:
        time_matches = snapshot.timestamp[11:16] == "15:00"
    return time_matches and 3 <= days_to_expiry <= 15


def select_max_pain_call(
    snapshot: ChainSnapshot,
    lot_size: int,
    include_optional_put: bool = False,
    allow_late_entry: bool = False,
) -> EntrySelection | None:
    if not _entry_window(snapshot, allow_late_entry):
        return None
    max_pain = calculate_max_pain(snapshot)
    calls = [quote for quote in snapshot.quotes if quote.option_type == "CE" and quote.strike >= max_pain * 1.05]
    if not calls:
        return None
    short_call = min(calls, key=lambda quote: quote.strike)
    legs = [EntryLeg("short_call", short_call, lot_size)]
    if include_optional_put:
        puts = [quote for quote in snapshot.quotes if quote.option_type == "PE" and quote.strike <= max_pain * 0.95]
        if puts:
            short_put = max(puts, key=lambda quote: quote.strike)
            legs.append(EntryLeg("short_put", short_put, lot_size))
    return EntrySelection(
        legs=tuple(legs),
        metadata={
            "entry_time": snapshot.timestamp,
            "symbol": snapshot.underlying,
            "max_pain": max_pain,
            "exit": "monthly_expiry_15:15",
            "stop": "none_by_default",
            "risk": "open_ended_option_selling_margin",
        },
    )


def settle_max_pain_call(selection: EntrySelection, exit_snapshot: ChainSnapshot, fees: float = 0.0) -> Trade:
    return settle_selection(selection, exit_snapshot, "max_pain_call_writing", fees)
