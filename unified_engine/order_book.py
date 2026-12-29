"""Order book (market depth) parsing and investigation tools.

Fetches live 5-level order book data from NSE quote APIs and provides
analysis for order-flow investigation: imbalance, spread, support /
resistance concentrations, depth-weighted prices and large-order detection.

Note: NSE does not redistribute historical order book (tick depth) data
for free — this module works with live snapshots.
"""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


@dataclass
class OrderBookLevel:
    """Single price level in the order book."""
    price: float
    quantity: int

    @property
    def notional(self) -> float:
        return self.price * self.quantity


@dataclass
class OrderBook:
    """Normalized 5-level order book snapshot."""
    symbol: str
    bids: list[OrderBookLevel] = field(default_factory=list)
    asks: list[OrderBookLevel] = field(default_factory=list)
    last_price: float = 0.0
    timestamp: datetime = field(default_factory=datetime.now)
    total_bid_quantity: int = 0
    total_ask_quantity: int = 0

    @classmethod
    def from_nse_quote(cls, symbol: str, quote: dict) -> "OrderBook":
        """Parse an NSE equity quote response into an OrderBook.

        Expects the quote dict to contain an ``orderBook`` key with
        ``buyPrice1..5``/``buyQuantity1..5`` and ``sellPrice1..5``/
        ``sellQuantity1..5`` fields as returned by NSE.
        """
        ob = quote.get("orderBook", quote)
        bids = []
        asks = []
        for i in range(1, 6):
            bp = ob.get(f"buyPrice{i}", 0) or 0
            bq = ob.get(f"buyQuantity{i}", 0) or 0
            sp = ob.get(f"sellPrice{i}", 0) or 0
            sq = ob.get(f"sellQuantity{i}", 0) or 0
            if bp and bq:
                bids.append(OrderBookLevel(price=float(bp), quantity=int(bq)))
            if sp and sq:
                asks.append(OrderBookLevel(price=float(sp), quantity=int(sq)))
        return cls(
            symbol=symbol,
            bids=bids,
            asks=asks,
            last_price=float(ob.get("lastPrice", 0) or 0),
            total_bid_quantity=int(ob.get("totalBuyQuantity", 0) or 0),
            total_ask_quantity=int(ob.get("totalSellQuantity", 0) or 0),
        )

    @property
    def best_bid(self) -> Optional[OrderBookLevel]:
        return self.bids[0] if self.bids else None

    @property
    def best_ask(self) -> Optional[OrderBookLevel]:
        return self.asks[0] if self.asks else None

    @property
    def bid_quantity(self) -> int:
        return sum(l.quantity for l in self.bids) or self.total_bid_quantity

    @property
    def ask_quantity(self) -> int:
        return sum(l.quantity for l in self.asks) or self.total_ask_quantity

    def imbalance(self) -> float:
        """Bid/ask quantity ratio in percent (50 = balanced).

        > 50 means bids dominate (bullish order flow),
        < 50 means asks dominate (bearish order flow).
        """
        bq, aq = self.bid_quantity, self.ask_quantity
        if bq + aq == 0:
            return 50.0
        return bq / (bq + aq) * 100

    def spread(self) -> tuple[float, float]:
        """Return (absolute spread, spread as % of last price)."""
        if not self.best_bid or not self.best_ask or not self.last_price:
            return (0.0, 0.0)
        absolute = self.best_ask.price - self.best_bid.price
        return (absolute, absolute / self.last_price * 100)

    def depth_weighted_price(self, side: str = "both") -> float:
        """Quantity-weighted average price across book levels."""
        levels = []
        if side in ("both", "bid"):
            levels += self.bids
        if side in ("both", "ask"):
            levels += self.asks
        total_q = sum(l.quantity for l in levels)
        if total_q == 0:
            return self.last_price
        return sum(l.notional for l in levels) / total_q

    def support_resistance(self, top_n: int = 3) -> dict:
        """Price levels with the largest concentrated quantities.

        Bid-side concentrations act as support, ask-side as resistance.
        """
        def top(levels: list[OrderBookLevel]) -> list[dict]:
            return [
                {"price": l.price, "quantity": l.quantity}
                for l in sorted(levels, key=lambda x: x.quantity, reverse=True)[:top_n]
            ]

        return {"support": top(self.bids), "resistance": top(self.asks)}

    def large_orders(self, threshold_ratio: float = 3.0) -> list[dict]:
        """Detect unusually large orders vs the level average.

        A level is flagged when its quantity exceeds
        ``threshold_ratio`` x the average quantity of the other levels
        on the same side.
        """
        flagged = []
        for side_name, levels in (("bid", self.bids), ("ask", self.asks)):
            if len(levels) < 2:
                continue
            quantities = [l.quantity for l in levels]
            avg = sum(quantities) / len(quantities)
            for level in levels:
                if avg > 0 and level.quantity >= threshold_ratio * avg:
                    flagged.append({
                        "side": side_name,
                        "price": level.price,
                        "quantity": level.quantity,
                        "ratio_to_avg": round(level.quantity / avg, 2),
                    })
        return flagged

    def signal(self) -> str:
        """Simple order-flow signal from imbalance and spread."""
        imb = self.imbalance()
        _, spread_pct = self.spread()
        if spread_pct > 0.5:
            return "wide_spread_avoid"
        if imb >= 60:
            return "bullish"
        if imb <= 40:
            return "bearish"
        return "neutral"

    def summary(self) -> dict:
        """Full investigation summary as a dict."""
        abs_spread, pct_spread = self.spread()
        return {
            "symbol": self.symbol,
            "last_price": self.last_price,
            "best_bid": self.best_bid.price if self.best_bid else None,
            "best_ask": self.best_ask.price if self.best_ask else None,
            "spread": round(abs_spread, 2),
            "spread_pct": round(pct_spread, 4),
            "bid_quantity": self.bid_quantity,
            "ask_quantity": self.ask_quantity,
            "imbalance_pct": round(self.imbalance(), 2),
            "depth_weighted_price": round(self.depth_weighted_price(), 2),
            "support_resistance": self.support_resistance(),
            "large_orders": self.large_orders(),
            "signal": self.signal(),
            "timestamp": self.timestamp.isoformat(),
        }
