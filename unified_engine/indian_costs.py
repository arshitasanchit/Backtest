"""Indian trading cost model.

Inspired by market-lab and monetery-terminal backtest engines.
Calculates realistic round-trip costs including:
- Brokerage (per order, with minimum)
- STT (Securities Transaction Tax)
- NSE transaction charges
- SEBI charges
- Stamp duty
- GST (18% on brokerage + txn + SEBI)
- Slippage
"""
from dataclasses import dataclass
from enum import Enum


class ProductType(Enum):
    MIS = "MIS"      # Intraday equity
    NRML = "NRML"    # Overnight equity / F&O
    CNC = "CNC"      # Delivery equity


class Segment(Enum):
    EQUITY = "equity"
    INDEX_FUTURES = "index_futures"
    STOCK_FUTURES = "stock_futures"
    INDEX_OPTIONS = "index_options"
    STOCK_OPTIONS = "stock_options"


@dataclass
class CostBreakdown:
    brokerage: float = 0.0
    stt: float = 0.0
    exchange_txn: float = 0.0
    sebi: float = 0.0
    stamp_duty: float = 0.0
    gst: float = 0.0
    slippage: float = 0.0

    @property
    def total(self) -> float:
        return (
            self.brokerage + self.stt + self.exchange_txn
            + self.sebi + self.stamp_duty + self.gst + self.slippage
        )

    def as_dict(self) -> dict:
        return {
            "brokerage": round(self.brokerage, 2),
            "stt": round(self.stt, 2),
            "exchange_txn": round(self.exchange_txn, 2),
            "sebi": round(self.sebi, 2),
            "stamp_duty": round(self.stamp_duty, 2),
            "gst": round(self.gst, 2),
            "slippage": round(self.slippage, 2),
            "total": round(self.total, 2),
        }


class IndianCostModel:
    """Calculate Indian trading costs per trade.

    Rate structure (approximate, as of 2024):
    - Brokerage: Rs 20 per order or 0.03% (whichever is lower) for intraday
    - STT: 0.025% on sell side (equity delivery), 0.025% on both sides (intraday)
           0.0625% on sell side (F&O options), 0.125% on futures sell
    - NSE txn: 0.00297% (equity), 0.00173% (F&O)
    - SEBI: 0.0001% (both sides)
    - Stamp duty: 0.003% (buy side equity), 0.002% (buy side F&O)
    - GST: 18% on (brokerage + txn + SEBI)
    """

    # Rate constants (fractions, not percentages)
    BROKERAGE_RATE = 0.0003       # 0.03%
    BROKERAGE_MIN = 20.0          # Rs 20 minimum per order
    STT_EQUITY_INTRADAY = 0.00025  # 0.025% on both buy and sell
    STT_EQUITY_DELIVERY = 0.00025  # 0.025% on sell only
    STT_FNO_OPTIONS = 0.00625      # 0.625% on premium (sell side)
    STT_FNO_FUTURES = 0.00125      # 0.125% on sell side
    NSE_TXN_EQUITY = 0.0000297     # 0.00297% x2 (both sides)
    NSE_TXN_FNO = 0.0000173        # 0.00173% x2 (both sides)
    SEBI_RATE = 0.000001           # 0.0001% x2
    STAMP_EQUITY = 0.00003         # 0.003% on buy
    STAMP_FNO = 0.00002            # 0.002% on buy
    GST_RATE = 0.18                # 18%
    SLIPPAGE_EQUITY = 0.0004       # 0.04% per side
    SLIPPAGE_FNO = 0.0002          # 0.02% per side

    def __init__(self, product: ProductType = ProductType.MIS):
        self.product = product

    def calculate(
        self,
        segment: Segment,
        side: str,  # "buy" or "sell"
        price: float,
        quantity: int,
        lot_size: int = 1,
    ) -> CostBreakdown:
        """Calculate costs for a single order.

        Args:
            segment: Market segment (equity, F&O, etc.)
            side: "buy" or "sell"
            price: Execution price per unit
            quantity: Number of units (already includes lot size)
            lot_size: Lot size for F&O (informational)

        Returns:
            CostBreakdown with itemized charges
        """
        notional = price * quantity
        is_fno = segment in (
            Segment.INDEX_FUTURES, Segment.STOCK_FUTURES,
            Segment.INDEX_OPTIONS, Segment.STOCK_OPTIONS,
        )
        is_option = segment in (Segment.INDEX_OPTIONS, Segment.STOCK_OPTIONS)

        costs = CostBreakdown()

        # Brokerage: lower of Rs 20 or 0.03% of notional
        costs.brokerage = min(self.BROKERAGE_MIN, self.BROKERAGE_RATE * notional)

        # STT
        if is_option:
            # STT on options: 0.625% on premium (sell side only for buyers, both for sellers)
            if side == "sell":
                costs.stt = self.STT_FNO_OPTIONS * notional
        elif is_fno:
            # Futures: 0.125% on sell side
            if side == "sell":
                costs.stt = self.STT_FNO_FUTURES * notional
        else:
            # Equity
            if self.product == ProductType.MIS:
                costs.stt = self.STT_EQUITY_INTRADAY * notional
            elif side == "sell":
                costs.stt = self.STT_EQUITY_DELIVERY * notional

        # NSE transaction charges (both sides)
        txn_rate = self.NSE_TXN_FNO if is_fno else self.NSE_TXN_EQUITY
        costs.exchange_txn = txn_rate * notional

        # SEBI charges (both sides)
        costs.sebi = self.SEBI_RATE * notional

        # Stamp duty (buy side only)
        if side == "buy":
            stamp_rate = self.STAMP_FNO if is_fno else self.STAMP_EQUITY
            costs.stamp_duty = stamp_rate * notional

        # GST: 18% on (brokerage + exchange_txn + sebi)
        taxable = costs.brokerage + costs.exchange_txn + costs.sebi
        costs.gst = self.GST_RATE * taxable

        # Slippage (per side)
        slip_rate = self.SLIPPAGE_FNO if is_fno else self.SLIPPAGE_EQUITY
        costs.slippage = slip_rate * notional

        return costs

    def round_trip_cost(
        self,
        segment: Segment,
        entry_price: float,
        exit_price: float,
        quantity: int,
    ) -> CostBreakdown:
        """Calculate total costs for a round-trip (buy + sell).

        Returns:
            Combined CostBreakdown for both legs
        """
        buy_costs = self.calculate(segment, "buy", entry_price, quantity)
        sell_costs = self.calculate(segment, "sell", exit_price, quantity)

        return CostBreakdown(
            brokerage=buy_costs.brokerage + sell_costs.brokerage,
            stt=buy_costs.stt + sell_costs.stt,
            exchange_txn=buy_costs.exchange_txn + sell_costs.exchange_txn,
            sebi=buy_costs.sebi + sell_costs.sebi,
            stamp_duty=buy_costs.stamp_duty + sell_costs.stamp_duty,
            gst=buy_costs.gst + sell_costs.gst,
            slippage=buy_costs.slippage + sell_costs.slippage,
        )

    def cost_as_pct(
        self,
        segment: Segment,
        price: float,
        quantity: int,
    ) -> float:
        """Calculate round-trip cost as a fraction of notional.

        Useful for backtesting position sizing.
        """
        costs = self.round_trip_cost(segment, price, price, quantity)
        notional = price * quantity * 2  # buy + sell notional
        return costs.total / notional if notional > 0 else 0.0
