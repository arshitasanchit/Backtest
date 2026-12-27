from collections import Counter
from dataclasses import dataclass, replace
from datetime import date, timedelta
from calendar import monthrange
from pathlib import Path
import re

from .chiraga import iter_chiraga_timestamp_groups
from .metrics import compute_metrics
from .models import ChainSnapshot, Trade
from .strategies.common import EntrySelection, settle_selection
from .strategies.jade_lizard import JadeParameters, select_jade_lizard
from .strategies.max_pain import select_max_pain_call


@dataclass
class OpenPosition:
    selection: EntrySelection
    expiry: str
    last_quotes: dict
    last_timestamp: str = ""


def _key(quote):
    return quote.option_type, quote.strike


def _new_position(selection: EntrySelection, expiry: str) -> OpenPosition:
    return OpenPosition(selection, expiry, {_key(leg.quote): leg.quote for leg in selection.legs}, selection.metadata["entry_time"])


def _update_last_quotes(position: OpenPosition, snapshot: ChainSnapshot) -> None:
    position.last_timestamp = snapshot.timestamp
    current = {_key(quote): quote for quote in snapshot.quotes}
    for leg in position.selection.legs:
        key = _key(leg.quote)
        if key in current:
            position.last_quotes[key] = current[key]


def _current_quote(position: OpenPosition, snapshot: ChainSnapshot, leg):
    key = _key(leg.quote)
    for quote in snapshot.quotes:
        if _key(quote) == key:
            return quote
    return position.last_quotes[key]


def _position_pnl(position: OpenPosition, snapshot: ChainSnapshot) -> float:
    pnl = 0.0
    for leg in position.selection.legs:
        current = _current_quote(position, snapshot, leg)
        if leg.role.startswith("short"):
            pnl += (leg.quote.mid - current.mid) * leg.quantity
        else:
            pnl += (current.mid - leg.quote.mid) * leg.quantity
    return pnl


def _exit_snapshot(position: OpenPosition, snapshot: ChainSnapshot) -> ChainSnapshot:
    quotes = []
    for leg in position.selection.legs:
        key = _key(leg.quote)
        current = next((quote for quote in snapshot.quotes if _key(quote) == key), None)
        quotes.append(current or replace(position.last_quotes[key], timestamp=snapshot.timestamp))
    return replace(snapshot, quotes=tuple(quotes))


def _make_trade(position: OpenPosition, snapshot: ChainSnapshot, strategy: str, brokerage_per_order: float):
    exit_snapshot = _exit_snapshot(position, snapshot)
    fees = brokerage_per_order * len(position.selection.legs) * 2
    trade = settle_selection(position.selection, exit_snapshot, strategy, fees)
    current_keys = {_key(quote) for quote in snapshot.quotes}
    stale_legs = sum(_key(leg.quote) not in current_keys for leg in position.selection.legs)
    return trade, stale_legs


def _calendar_from_paths(paths) -> list[date]:
    dates = []
    for path in paths:
        match = re.search(r"(\d{8})", Path(path).name)
        if match:
            dates.append(datetime_from_string(match.group(1)))
    return sorted(set(dates))


def datetime_from_string(value: str) -> date:
    return date(int(value[:4]), int(value[4:6]), int(value[6:8]))


def _previous_trading_date(target: date, calendar: list[date]) -> date:
    eligible = [day for day in calendar if day <= target]
    return max(eligible) if eligible else target


def _last_tuesday(year: int, month: int) -> date:
    last_day = date(year, month, monthrange(year, month)[1])
    return last_day - timedelta(days=(last_day.weekday() - 1) % 7)


def monthly_expiry_for_date(entry_date: date) -> date:
    current_month_expiry = _last_tuesday(entry_date.year, entry_date.month)
    if entry_date <= current_month_expiry:
        return current_month_expiry
    if entry_date.month == 12:
        return _last_tuesday(entry_date.year + 1, 1)
    return _last_tuesday(entry_date.year, entry_date.month + 1)


def _jade_exit_reason(position: OpenPosition, snapshot: ChainSnapshot, calendar: list[date]):
    current_date = date.fromisoformat(snapshot.timestamp[:10])
    expiry_date = date.fromisoformat(position.expiry)
    current_time = snapshot.timestamp[11:19]
    if current_date > expiry_date or current_date == expiry_date and current_time >= "15:15:00":
        return "expiry_backstop"
    scheduled_date = _previous_trading_date(expiry_date - timedelta(days=2), calendar)
    if current_date == scheduled_date and current_time >= "15:15:00":
        return "dte_exit"
    if current_date > scheduled_date:
        return "dte_exit_late"
    return None


def _max_pain_exit_reason(position: OpenPosition, snapshot: ChainSnapshot):
    current_date = date.fromisoformat(snapshot.timestamp[:10])
    expiry_date = date.fromisoformat(position.expiry)
    current_time = snapshot.timestamp[11:19]
    if current_date > expiry_date:
        return "expiry_exit_late"
    if current_date == expiry_date and current_time >= "15:15:00":
        return "expiry_exit"
    return None


def _record(trade: Trade, reason: str, stale_legs: int) -> dict:
    return {
        "entry_time": trade.entry_time,
        "exit_time": trade.exit_time,
        "symbol": trade.symbol,
        "quantity": trade.quantity,
        "gross_pnl": trade.gross_pnl,
        "fees": trade.fees,
        "net_pnl": trade.net_pnl,
        "exit_reason": reason,
        "stale_legs": stale_legs,
    }


def _open_records(positions: dict) -> list[dict]:
    records = []
    for expiry, position in sorted(positions.items()):
        records.append({
            "expiry": expiry,
            "entry_time": position.selection.metadata["entry_time"],
            "last_timestamp": position.last_timestamp,
            "legs": [{"role": leg.role, "strike": leg.quote.strike, "option_type": leg.quote.option_type} for leg in position.selection.legs],
        })
    return records


def _metrics(records: list[dict], gross: bool = False) -> dict:
    trades = []
    for record in records:
        fees = 0.0 if gross else record["fees"]
        trades.append(Trade("research", record["entry_time"], record["exit_time"], record["symbol"], record["quantity"], record["gross_pnl"], fees))
    return compute_metrics(trades)


def run_research_backtests(paths, lot_size: int = 65, brokerage_per_order: float = 20.0, jade_parameters: JadeParameters = JadeParameters()) -> dict:
    paths = sorted(str(path) for path in paths)
    calendar = _calendar_from_paths(paths)
    jade_open = {}
    max_pain_open = {}
    jade_records = []
    max_pain_records = []
    jade_skipped = Counter()
    max_pain_skipped = Counter()
    jade_attempted_dates = set()
    max_pain_attempted_dates = set()
    first_timestamp = None
    last_timestamp = None
    for path in paths:
        for timestamp, snapshots in iter_chiraga_timestamp_groups(path):
            first_timestamp = first_timestamp or timestamp
            last_timestamp = timestamp
            by_expiry = {snapshot.expiry: snapshot for snapshot in snapshots}
            for expiry, position in list(jade_open.items()):
                snapshot = by_expiry.get(expiry)
                if snapshot is None:
                    continue
                _update_last_quotes(position, snapshot)
                pnl = _position_pnl(position, snapshot)
                initial_credit = position.selection.metadata["credit"] * lot_size
                reason = None
                if pnl >= jade_parameters.target_pct * initial_credit:
                    reason = "target"
                elif pnl <= -jade_parameters.stop_x_credit * initial_credit:
                    reason = "stop"
                else:
                    reason = _jade_exit_reason(position, snapshot, calendar)
                if reason:
                    trade, stale_legs = _make_trade(position, snapshot, "jade_lizard", brokerage_per_order)
                    jade_records.append(_record(trade, reason, stale_legs))
                    del jade_open[expiry]
            for expiry, position in list(max_pain_open.items()):
                snapshot = by_expiry.get(expiry)
                if snapshot is None:
                    continue
                _update_last_quotes(position, snapshot)
                reason = _max_pain_exit_reason(position, snapshot)
                if reason:
                    trade, stale_legs = _make_trade(position, snapshot, "max_pain_call_writing", brokerage_per_order)
                    max_pain_records.append(_record(trade, reason, stale_legs))
                    del max_pain_open[expiry]
            current_date = date.fromisoformat(timestamp[:10])
            current_time = timestamp[11:19]
            if "09:30:00" <= current_time <= "10:00:00" and current_date not in jade_attempted_dates and by_expiry:
                jade_attempted_dates.add(current_date)
                monthly_expiry = monthly_expiry_for_date(current_date).isoformat()
                if monthly_expiry not in by_expiry:
                    jade_skipped["monthly_contract_unavailable"] += 1
                elif monthly_expiry in jade_open:
                    jade_skipped["jade_already_open"] += 1
                else:
                    selection = select_jade_lizard(by_expiry[monthly_expiry], lot_size, jade_parameters)
                    if selection is None:
                        jade_skipped["jade_no_qualifying_entry"] += 1
                    else:
                        jade_open[monthly_expiry] = _new_position(selection, monthly_expiry)
            if "15:00:00" <= current_time <= "15:30:00" and current_date not in max_pain_attempted_dates and by_expiry:
                max_pain_attempted_dates.add(current_date)
                monthly_expiry = monthly_expiry_for_date(current_date).isoformat()
                if monthly_expiry not in by_expiry:
                    max_pain_skipped["monthly_contract_unavailable"] += 1
                elif monthly_expiry in max_pain_open:
                    max_pain_skipped["max_pain_already_open"] += 1
                else:
                    selection = select_max_pain_call(by_expiry[monthly_expiry], lot_size, allow_late_entry=True)
                    if selection is None:
                        max_pain_skipped["max_pain_no_qualifying_entry"] += 1
                    else:
                        max_pain_open[monthly_expiry] = _new_position(selection, monthly_expiry)
    for day in calendar:
        if day not in jade_attempted_dates:
            jade_skipped["jade_entry_window_missing"] += 1
        if day not in max_pain_attempted_dates:
            max_pain_skipped["max_pain_entry_window_missing"] += 1
    return {
        "data": {
            "files": len(paths),
            "first_timestamp": first_timestamp,
            "last_timestamp": last_timestamp,
            "trading_dates": len(calendar),
        },
        "assumptions": [
            "Monthly expiry is inferred as the last Tuesday of the entry month, or next month after that expiry.",
            "Entry uses the first available snapshot in the scheduled window; the actual timestamp is retained.",
            "Chiraga LTP is used as the fill price because bid/ask quotes are unavailable.",
            "Missing delta is estimated from IV using Black-Scholes with a 6.5% risk-free rate and zero dividend yield.",
            "Fees include brokerage only; statutory charges, taxes and bid/ask slippage are excluded.",
            "Positions without a complete exit in the downloaded data remain open and are excluded from closed-trade metrics.",
        ],
        "jade_lizard": {
            "closed_trades": len(jade_records),
            "open_positions": len(jade_open),
            "open_position_details": _open_records(jade_open),
            "skipped": dict(jade_skipped),
            "metrics_gross": _metrics(jade_records, gross=True),
            "metrics_brokerage_only": _metrics(jade_records),
            "trades": jade_records,
        },
        "max_pain": {
            "closed_trades": len(max_pain_records),
            "open_positions": len(max_pain_open),
            "open_position_details": _open_records(max_pain_open),
            "skipped": dict(max_pain_skipped),
            "metrics_gross": _metrics(max_pain_records, gross=True),
            "metrics_brokerage_only": _metrics(max_pain_records),
            "trades": max_pain_records,
        },
    }
