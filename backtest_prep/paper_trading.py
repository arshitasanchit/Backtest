from dataclasses import dataclass
from datetime import date

from .metrics import compute_metrics
from .models import ChainSnapshot, Trade
from .strategies.common import EntrySelection, settle_selection
from .strategies.max_pain import select_max_pain_call


@dataclass
class PaperPosition:
    selection: EntrySelection
    expiry: str
    reserved_margin: float


def _trade_record(trade: Trade) -> dict:
    return {
        "strategy": trade.strategy,
        "entry_time": trade.entry_time,
        "exit_time": trade.exit_time,
        "symbol": trade.symbol,
        "quantity": trade.quantity,
        "gross_pnl": trade.gross_pnl,
        "fees": trade.fees,
        "net_pnl": trade.net_pnl,
    }


class PaperTradingBot:
    def __init__(
        self,
        lot_size: int,
        official_expiries,
        initial_cash: float = 100000,
        costs_per_order: float = 20,
        margin_per_lot: float | None = None,
    ):
        if lot_size <= 0:
            raise ValueError("lot_size must be positive")
        if initial_cash < 0 or costs_per_order < 0:
            raise ValueError("cash and costs cannot be negative")
        if margin_per_lot is not None and margin_per_lot < 0:
            raise ValueError("margin_per_lot cannot be negative")
        expiries = frozenset(str(value) for value in official_expiries)
        if not expiries:
            raise ValueError("official_expiries is required")
        for expiry in expiries:
            date.fromisoformat(expiry)
        self.lot_size = lot_size
        self.official_expiries = expiries
        self.initial_cash = float(initial_cash)
        self.cash = float(initial_cash)
        self.costs_per_order = float(costs_per_order)
        self.margin_per_lot = margin_per_lot
        self.reserved_margin = 0.0
        self.position = None
        self.closed_trades = []
        self.events = []

    def _event(self, snapshot: ChainSnapshot, event: str, **details) -> dict:
        record = {"timestamp": snapshot.timestamp, "mode": "paper", "event": event, **details}
        self.events.append(record)
        return record

    def _process_entry(self, snapshot: ChainSnapshot):
        if snapshot.expiry not in self.official_expiries:
            return None
        selection = select_max_pain_call(snapshot, self.lot_size, allow_late_entry=False)
        if selection is None:
            return None
        margin = self.margin_per_lot * self.lot_size if self.margin_per_lot is not None else 0.0
        if self.cash - self.reserved_margin < margin + self.costs_per_order:
            return self._event(
                snapshot,
                "paper_skip",
                reason="insufficient_paper_margin",
                expiry=snapshot.expiry,
            )
        leg = selection.legs[0]
        entry_price = leg.quote.mid
        credit = entry_price * leg.quantity
        self.cash += credit - self.costs_per_order
        self.reserved_margin += margin
        self.position = PaperPosition(selection, snapshot.expiry, margin)
        return self._event(
            snapshot,
            "paper_entry",
            expiry=snapshot.expiry,
            strike=leg.quote.strike,
            option_type=leg.quote.option_type,
            quantity=leg.quantity,
            entry_price=entry_price,
            credit=credit,
            margin_reserved=margin,
            cash_balance=self.cash,
        )

    def _process_exit(self, snapshot: ChainSnapshot):
        position = self.position
        expiry_date = date.fromisoformat(position.expiry)
        current_date = date.fromisoformat(snapshot.timestamp[:10])
        if current_date > expiry_date:
            return self._event(
                snapshot,
                "paper_error",
                reason="exit_window_missed",
                expiry=position.expiry,
            )
        if snapshot.expiry != position.expiry or current_date < expiry_date:
            return None
        if snapshot.timestamp[11:19] < "15:15:00":
            return None
        try:
            trade = settle_selection(
                position.selection,
                snapshot,
                "max_pain_call_writing",
                fees=2 * self.costs_per_order,
            )
        except ValueError:
            return self._event(
                snapshot,
                "paper_error",
                reason="exit_quote_missing",
                expiry=position.expiry,
            )
        leg = position.selection.legs[0]
        exit_quote = next(
            quote for quote in snapshot.quotes
            if quote.option_type == leg.quote.option_type and quote.strike == leg.quote.strike
        )
        self.cash -= exit_quote.mid * leg.quantity + self.costs_per_order
        self.reserved_margin = max(0.0, self.reserved_margin - position.reserved_margin)
        self.closed_trades.append(trade)
        self.position = None
        return self._event(
            snapshot,
            "paper_exit",
            expiry=position.expiry,
            strike=leg.quote.strike,
            option_type=leg.quote.option_type,
            quantity=leg.quantity,
            exit_price=exit_quote.mid,
            gross_pnl=trade.gross_pnl,
            fees=trade.fees,
            net_pnl=trade.net_pnl,
            cash_balance=self.cash,
        )

    def process(self, snapshot: ChainSnapshot):
        if snapshot.underlying != "NIFTY":
            return self._event(snapshot, "paper_skip", reason="unsupported_underlying")
        if self.position is not None:
            return self._process_exit(snapshot)
        return self._process_entry(snapshot)

    def run(self, snapshots) -> dict:
        for snapshot in sorted(snapshots, key=lambda item: item.timestamp):
            self.process(snapshot)
        open_positions = []
        if self.position is not None:
            position = self.position
            open_positions.append({
                "expiry": position.expiry,
                "entry_time": position.selection.metadata["entry_time"],
                "reserved_margin": position.reserved_margin,
                "legs": [
                    {
                        "role": leg.role,
                        "strike": leg.quote.strike,
                        "option_type": leg.quote.option_type,
                        "quantity": leg.quantity,
                    }
                    for leg in position.selection.legs
                ],
            })
        return {
            "mode": "paper_only",
            "strategy": "max_pain_call_writing",
            "initial_cash": self.initial_cash,
            "cash_balance": self.cash,
            "reserved_margin": self.reserved_margin,
            "closed_trades": [_trade_record(trade) for trade in self.closed_trades],
            "open_positions": open_positions,
            "metrics": compute_metrics(self.closed_trades),
            "events": self.events,
            "assumptions": [
                "Paper trading only: no real money, orders, broker connection or deployment is used.",
                "Entries use the exact 15:00 Max Pain rule; late entries are not allowed.",
                "Exits use the official monthly expiry at or after 15:15; missing exit quotes are not filled from stale data.",
                "Fills use bid/ask mid or last price as simulated paper fills.",
                "Costs are charged per simulated order; statutory taxes and slippage are not separately modeled.",
                "Open positions are excluded from closed-trade metrics.",
                "While a position is open, cash_balance includes its entry credit and is not mark-to-market equity.",
            ],
        }
