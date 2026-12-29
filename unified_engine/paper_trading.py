"""Paper trading engine with virtual order fills.

Inspired by SukhendraRompally/Options-Trading-Bot-India:
- BrokerInterface pattern (paper/live switch with one flag)
- PaperBroker fills orders against real market quotes
- Indian charges calculation per order
- Position and trade tracking
- Market hours awareness

This module provides a paper trading simulation that:
1. Fetches real-time quotes from NSE data sources
2. Simulates order fills at real market prices
3. Tracks positions and P&L
4. Calculates Indian statutory charges (STT, GST, SEBI, etc.)
"""
import logging
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, time as dt_time
from enum import Enum
from typing import Optional

import pandas as pd

from indian_costs import IndianCostModel, Segment, ProductType, CostBreakdown
from data_sources.factory import DataSourceFactory
from data_sources.base import OptionChainData

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Enums & Models
# ---------------------------------------------------------------------------

class OrderSide(Enum):
    BUY = "BUY"
    SELL = "SELL"


class OrderStatus(Enum):
    PENDING = "PENDING"
    FILLED = "FILLED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"


class OrderType(Enum):
    MARKET = "MARKET"
    LIMIT = "LIMIT"


@dataclass
class OrderRequest:
    symbol: str
    strike: float
    option_type: str  # "CE" or "PE"
    side: OrderSide
    quantity: int
    order_type: OrderType = OrderType.MARKET
    limit_price: Optional[float] = None
    product: str = "NRML"


@dataclass
class OrderResult:
    order_id: str
    status: OrderStatus
    symbol: str
    side: OrderSide
    quantity: int
    fill_price: float
    charges: float = 0.0
    timestamp: datetime = field(default_factory=datetime.now)


@dataclass
class Position:
    symbol: str
    strike: float
    option_type: str
    quantity: int  # net: positive=long, negative=short
    avg_price: float
    current_price: float = 0.0
    unrealized_pnl: float = 0.0

    def update_price(self, price: float):
        self.current_price = price
        if self.quantity != 0:
            self.unrealized_pnl = (price - self.avg_price) * self.quantity


@dataclass
class Trade:
    order_id: str
    symbol: str
    side: OrderSide
    quantity: int
    price: float
    charges: float
    timestamp: datetime
    is_paper: bool = True


# ---------------------------------------------------------------------------
# Market Hours
# ---------------------------------------------------------------------------

class MarketHours:
    """NSE market hours: 09:15–15:30 IST, Monday–Friday."""

    OPEN_TIME = dt_time(9, 15)
    CLOSE_TIME = dt_time(15, 30)

    @classmethod
    def is_open(cls) -> bool:
        now = datetime.now()
        if now.weekday() >= 5:  # Saturday=5, Sunday=6
            return False
        current = now.time()
        return cls.OPEN_TIME <= current <= cls.CLOSE_TIME

    @classmethod
    def next_open(cls) -> datetime:
        now = datetime.now()
        days_ahead = 0
        if now.weekday() >= 5 or now.time() > cls.CLOSE_TIME:
            days_ahead = (7 - now.weekday()) % 7 or 3  # Next Monday
        next_day = now.replace(hour=9, minute=15, second=0, microsecond=0) + pd.Timedelta(days=days_ahead)
        return next_day.to_pydatetime()


# ---------------------------------------------------------------------------
# Paper Broker
# ---------------------------------------------------------------------------

class PaperBroker:
    """Virtual broker — fills orders against real market quotes.

    Implements the same interface as a live broker would, so strategies
    can't tell the difference. Orders are filled at real NSE prices
    with realistic slippage and Indian statutory charges.
    """

    def __init__(
        self,
        initial_capital: float = 100000.0,
        data_source=None,
        slippage_pct: float = 0.05,
    ):
        self.capital = initial_capital
        self.initial_capital = initial_capital
        self.positions: dict[str, Position] = {}
        self.trades: list[Trade] = []
        self.orders: dict[str, OrderResult] = {}
        self._order_counter = 0
        self.slippage_pct = slippage_pct
        self.cost_model = IndianCostModel(product=ProductType.NRML)

        # Data source for real quotes
        if data_source is None:
            try:
                data_source = DataSourceFactory.create()
            except RuntimeError:
                log.warning("No data source available — paper trading in simulation mode")
                data_source = None
        self.data_source = data_source
        self._lock = threading.Lock()

    # -- Order management ------------------------------------------------

    def place_order(self, request: OrderRequest) -> OrderResult:
        """Place a paper order. Fills immediately at market price."""
        with self._lock:
            self._order_counter += 1
            order_id = f"PAPER_{self._order_counter:06d}"

            # Get current market price
            fill_price = self._get_fill_price(request)
            if fill_price is None:
                result = OrderResult(
                    order_id=order_id,
                    status=OrderStatus.REJECTED,
                    symbol=request.symbol,
                    side=request.side,
                    quantity=request.quantity,
                    fill_price=0.0,
                )
                self.orders[order_id] = result
                return result

            # Calculate charges
            segment = Segment.STOCK_OPTIONS if "NIFTY" not in request.symbol.upper() else Segment.INDEX_OPTIONS
            notional = fill_price * request.quantity
            costs = self.cost_model.calculate(
                segment=segment,
                side=request.side.value.lower(),
                price=fill_price,
                quantity=request.quantity,
            )

            # Check capital (for buy orders)
            total_cost = notional + costs.total
            if request.side == OrderSide.BUY and total_cost > self.capital:
                result = OrderResult(
                    order_id=order_id,
                    status=OrderStatus.REJECTED,
                    symbol=request.symbol,
                    side=request.side,
                    quantity=request.quantity,
                    fill_price=fill_price,
                    charges=costs.total,
                )
                self.orders[order_id] = result
                log.warning(f"Order {order_id} rejected: insufficient capital")
                return result

            # Update capital
            if request.side == OrderSide.BUY:
                self.capital -= total_cost
            else:
                self.capital += notional - costs.total

            # Update position
            self._update_position(request, fill_price)

            # Record trade
            trade = Trade(
                order_id=order_id,
                symbol=request.symbol,
                side=request.side,
                quantity=request.quantity,
                price=fill_price,
                charges=costs.total,
                timestamp=datetime.now(),
            )
            self.trades.append(trade)

            result = OrderResult(
                order_id=order_id,
                status=OrderStatus.FILLED,
                symbol=request.symbol,
                side=request.side,
                quantity=request.quantity,
                fill_price=fill_price,
                charges=costs.total,
            )
            self.orders[order_id] = result
            log.info(f"Paper order {order_id} FILLED: {request.side.value} {request.quantity} {request.symbol} @ {fill_price:.2f}, charges={costs.total:.2f}")
            return result

    def cancel_order(self, order_id: str):
        if order_id in self.orders:
            self.orders[order_id].status = OrderStatus.CANCELLED

    def get_positions(self) -> list[Position]:
        return list(self.positions.values())

    def get_balance(self) -> float:
        return self.capital

    def get_portfolio_value(self) -> float:
        """Total portfolio value = cash + unrealized P&L."""
        unrealized = sum(p.unrealized_pnl for p in self.positions.values())
        return self.capital + unrealized

    # -- Internals --------------------------------------------------------

    def _get_fill_price(self, request: OrderRequest) -> Optional[float]:
        """Get fill price from real market data with slippage."""
        if self.data_source is None:
            # Simulation mode — return a placeholder price
            return 100.0 + (self._order_counter * 0.5)

        try:
            chain = self.data_source.get_option_chain(request.symbol)
            for strike_data in chain.strikes:
                if abs(strike_data["strike"] - request.strike) < 0.01:
                    leg = strike_data.get(request.option_type.lower(), {})
                    price = leg.get("last_price", 0)
                    if price > 0:
                        # Apply slippage
                        if request.side == OrderSide.BUY:
                            return price * (1 + self.slippage_pct / 100)
                        else:
                            return price * (1 - self.slippage_pct / 100)
            return None
        except Exception as e:
            log.warning(f"Could not fetch price for {request.symbol}: {e}")
            return None

    def _update_position(self, request: OrderRequest, fill_price: float):
        key = f"{request.symbol}_{request.strike}_{request.option_type}"
        signed_qty = request.quantity if request.side == OrderSide.BUY else -request.quantity

        if key in self.positions:
            pos = self.positions[key]
            new_qty = pos.quantity + signed_qty
            if new_qty == 0:
                del self.positions[key]
            else:
                # Average price calculation
                total_qty = abs(pos.quantity) + abs(signed_qty)
                pos.avg_price = (
                    (pos.avg_price * abs(pos.quantity) + fill_price * abs(signed_qty)) / total_qty
                )
                pos.quantity = new_qty
        else:
            self.positions[key] = Position(
                symbol=request.symbol,
                strike=request.strike,
                option_type=request.option_type,
                quantity=signed_qty,
                avg_price=fill_price,
            )

    # -- Reporting ---------------------------------------------------------

    def get_summary(self) -> dict:
        positions = self.get_positions()
        total_unrealized = sum(p.unrealized_pnl for p in positions)
        total_charges = sum(t.charges for t in self.trades)
        return {
            "initial_capital": self.initial_capital,
            "cash_balance": round(self.capital, 2),
            "unrealized_pnl": round(total_unrealized, 2),
            "portfolio_value": round(self.get_portfolio_value(), 2),
            "total_charges_paid": round(total_charges, 2),
            "total_trades": len(self.trades),
            "open_positions": len(positions),
            "positions": [
                {
                    "symbol": p.symbol,
                    "strike": p.strike,
                    "type": p.option_type,
                    "quantity": p.quantity,
                    "avg_price": round(p.avg_price, 2),
                    "unrealized_pnl": round(p.unrealized_pnl, 2),
                }
                for p in positions
            ],
        }


# ---------------------------------------------------------------------------
# Paper Trading Runner
# ---------------------------------------------------------------------------

class PaperTradingRunner:
    """Continuous paper trading runner.

    Runs a loop that:
    1. Checks market hours
    2. Fetches live quotes
    3. Updates position P&L
    4. Can execute strategy signals
    """

    def __init__(self, broker: PaperBroker, poll_interval: int = 5):
        self.broker = broker
        self.poll_interval = poll_interval
        self._running = False
        self._thread: Optional[threading.Thread] = None

    def start(self):
        """Start the paper trading loop in a background thread."""
        self._running = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        log.info("Paper trading runner started")

    def stop(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=5)
        log.info("Paper trading runner stopped")

    def _loop(self):
        while self._running:
            if not MarketHours.is_open():
                log.info("Market closed. Waiting...")
                time.sleep(60)
                continue

            # Update position prices
            for pos in self.broker.get_positions():
                try:
                    if self.broker.data_source:
                        chain = self.broker.data_source.get_option_chain(pos.symbol)
                        for sd in chain.strikes:
                            if abs(sd["strike"] - pos.strike) < 0.01:
                                leg = sd.get(pos.option_type.lower(), {})
                                price = leg.get("last_price", pos.current_price)
                                if price > 0:
                                    pos.update_price(price)
                                break
                except Exception as e:
                    log.warning(f"Price update failed for {pos.symbol}: {e}")

            time.sleep(self.poll_interval)

    def run_once(self):
        """Run a single tick (for testing)."""
        for pos in self.broker.get_positions():
            if self.broker.data_source:
                try:
                    chain = self.broker.data_source.get_option_chain(pos.symbol)
                    for sd in chain.strikes:
                        if abs(sd["strike"] - pos.strike) < 0.01:
                            leg = sd.get(pos.option_type.lower(), {})
                            price = leg.get("last_price", pos.current_price)
                            if price > 0:
                                pos.update_price(price)
                            break
                except Exception:
                    pass
        return self.broker.get_summary()
