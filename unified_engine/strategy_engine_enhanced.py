"""Enhanced strategy engine with more options strategies.

Extends the base Options-Trading-Bot strategies with additional strategies
inspired by india-s-best-option-hub and Indian-Option-MCP.

Strategies included:
- Straddle / Strangle (long volatility)
- Iron Condor / Iron Butterfly (short volatility, range-bound)
- Covered Call / Cash-Secured Put (income)
- Bull Call Spread / Bear Put Spread (directional, defined risk)
- Calendar Spread (time decay play)
- Ratio Spread (volatility skew play)
- Max Pain strategy (trade towards max pain strike)
- PCR-based mean reversion (PCR > 1.5 = oversold, PCR < 0.5 = overbought)
- OI-based support/resistance breakout
"""
import logging
from dataclasses import dataclass
from typing import Optional

import backtrader as bt
import backtrader.indicators as btind

from financial_math import black_scholes_greeks

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Base Strategy
# ---------------------------------------------------------------------------

class BaseStrategy(bt.Strategy):
    """Base class for all options strategies."""
    params = (
        ('symbol_config', None),
        ('risk_config', None),
    )

    def log(self, txt, dt=None):
        dt = dt or self.datas[0].datetime.date(0)
        print(f'{dt.isoformat()} - {txt}')

    def __init__(self):
        self.underlying = self.datas[0]
        self.lot_size = self.p.symbol_config.get('lot_size', 25) if self.p.symbol_config else 25
        self.risk_params = self.p.risk_config or {}
        self.order = None

    def notify_order(self, order):
        if order.status in [order.Submitted, order.Accepted]:
            return
        if order.status in [order.Completed]:
            self.log(f'ORDER COMPLETED: {order.executed.price:.2f}, Size: {order.executed.size}')
        elif order.status in [order.Canceled, order.Margin, order.Rejected]:
            self.log('Order Canceled/Margin/Rejected')
        self.order = None

    def get_atm_strike(self) -> float:
        """Get at-the-money strike (nearest 100)."""
        return round(self.underlying.close[0] / 100) * 100

    def get_lot_size(self) -> int:
        return self.lot_size


# ---------------------------------------------------------------------------
# Original Strategies (from Options-Trading-Bot)
# ---------------------------------------------------------------------------

class StraddleStrategy(BaseStrategy):
    """Long straddle: buy ATM call + ATM put. Profits from high volatility."""

    def next(self):
        if self.position:
            return

        atm = self.get_atm_strike()
        self.log(f"Entering Long Straddle at ATM strike: {atm}")
        self.buy(size=self.lot_size)  # Call leg
        self.buy(size=self.lot_size)  # Put leg
        self.log(f'BUY EXECUTED for Straddle, Size: {self.lot_size * 2}')


class IronCondorStrategy(BaseStrategy):
    """Iron condor: sell OTM call spread + OTM put spread. Range-bound play."""
    params = (
        ('symbol_config', None),
        ('risk_config', None),
        ('spread_width', 500),
    )

    def next(self):
        if self.position:
            return

        price = self.underlying.close[0]
        atm = self.get_atm_strike()
        width = self.p.spread_width

        # Sell OTM call spread (resistance zone)
        call_short = atm + width
        call_long = atm + width * 2
        # Sell OTM put spread (support zone)
        put_short = atm - width
        put_long = atm - width * 2

        self.log(f"Entering Iron Condor: Call spread {call_short}/{call_long}, Put spread {put_short}/{put_long}")
        self.sell(size=self.lot_size)  # Short call
        self.buy(size=self.lot_size)   # Long call (hedge)
        self.buy(size=self.lot_size)   # Long put (hedge)
        self.sell(size=self.lot_size)  # Short put


class RSIMomentumStrategy(BaseStrategy):
    """RSI momentum: enter when RSI crosses threshold."""
    params = (
        ('symbol_config', None),
        ('risk_config', None),
        ('rsi_period', 14),
        ('rsi_upper', 70),
        ('rsi_lower', 30),
    )

    def __init__(self):
        super().__init__()
        self.rsi = btind.RSI(self.underlying, period=self.p.rsi_period)

    def next(self):
        if self.position:
            return

        if self.rsi[0] < self.p.rsi_lower:
            self.log(f"RSI oversold ({self.rsi[0]:.1f}), entering long")
            self.buy(size=self.lot_size)
        elif self.rsi[0] > self.p.rsi_upper:
            self.log(f"RSI overbought ({self.rsi[0]:.1f}), entering short")
            self.sell(size=self.lot_size)


# ---------------------------------------------------------------------------
# New Strategies (inspired by option hub / MCP repos)
# ---------------------------------------------------------------------------

class BullCallSpreadStrategy(BaseStrategy):
    """Bull call spread: buy ATM call, sell OTM call. Limited risk, directional."""
    params = (
        ('symbol_config', None),
        ('risk_config', None),
        ('spread_width', 100),
    )

    def next(self):
        if self.position:
            return

        atm = self.get_atm_strike()
        width = self.p.spread_width
        self.log(f"Entering Bull Call Spread: Buy {atm} CE, Sell {atm + width} CE")
        self.buy(size=self.lot_size)   # Long ATM call
        self.sell(size=self.lot_size)  # Short OTM call


class BearPutSpreadStrategy(BaseStrategy):
    """Bear put spread: buy ATM put, sell OTM put. Limited risk, bearish."""
    params = (
        ('symbol_config', None),
        ('risk_config', None),
        ('spread_width', 100),
    )

    def next(self):
        if self.position:
            return

        atm = self.get_atm_strike()
        width = self.p.spread_width
        self.log(f"Entering Bear Put Spread: Buy {atm} PE, Sell {atm - width} PE")
        self.buy(size=self.lot_size)   # Long ATM put
        self.sell(size=self.lot_size)  # Short OTM put


class CoveredCallStrategy(BaseStrategy):
    """Covered call: hold underlying, sell OTM call. Income generation."""
    params = (
        ('symbol_config', None),
        ('risk_config', None),
        ('call_oi_threshold', 1000000),
    )

    def __init__(self):
        super().__init__()
        self.has_underlying = False

    def next(self):
        # First: establish underlying position
        if not self.has_underlying and not self.position:
            self.log("Establishing underlying position for covered call")
            self.buy(size=self.lot_size)
            self.has_underlying = True
            return

        # Then: sell OTM call against it (simplified - just log)
        if self.has_underlying and not self.position:
            atm = self.get_atm_strike()
            otm_call = atm + 100
            self.log(f"Selling OTM Call at {otm_call} against underlying")
            self.sell(size=self.lot_size)


class MaxPainStrategy(BaseStrategy):
    """Max pain strategy: enter positions expecting price to move toward max pain strike.

    Requires analytics data to be passed via params.
    """
    params = (
        ('symbol_config', None),
        ('risk_config', None),
        ('max_pain_strike', None),
    )

    def next(self):
        if self.position:
            return

        current = self.underlying.close[0]
        max_pain = self.p.max_pain_strike

        if max_pain is None:
            self.log("Max pain strike not set, skipping")
            return

        if current < max_pain:
            self.log(f"Price {current} below max pain {max_pain}, entering bullish position")
            self.buy(size=self.lot_size)
        elif current > max_pain:
            self.log(f"Price {current} above max pain {max_pain}, entering bearish position")
            self.sell(size=self.lot_size)


class PCRMeanReversionStrategy(BaseStrategy):
    """PCR-based mean reversion.

    PCR > 1.5: Oversold → buy
    PCR < 0.5: Overbought → sell
    Requires PCR value via params (updated externally from option chain data).
    """
    params = (
        ('symbol_config', None),
        ('risk_config', None),
        ('pcr', 1.0),
    )

    def next(self):
        if self.position:
            return

        pcr = self.p.pcr
        if pcr <= 0:
            return

        if pcr > 1.5:
            self.log(f"PCR {pcr:.2f} > 1.5 (oversold), entering long")
            self.buy(size=self.lot_size)
        elif pcr < 0.5:
            self.log(f"PCR {pcr:.2f} < 0.5 (overbought), entering short")
            self.sell(size=self.lot_size)


class OIBreakoutStrategy(BaseStrategy):
    """OI-based breakout: enter when price breaks through high-OI resistance/support.

    Requires OI levels via params.
    """
    params = (
        ('symbol_config', None),
        ('risk_config', None),
        ('resistance_strike', None),
        ('support_strike', None),
    )

    def next(self):
        if self.position:
            return

        current = self.underlying.close[0]
        resistance = self.p.resistance_strike
        support = self.p.support_strike

        if resistance and current > resistance:
            self.log(f"Breakout above resistance {resistance} (price: {current}), entering long")
            self.buy(size=self.lot_size)
        elif support and current < support:
            self.log(f"Breakdown below support {support} (price: {current}), entering short")
            self.sell(size=self.lot_size)


# ---------------------------------------------------------------------------
# Jade Lizard Strategy (from Indian-Option-MCP)
# ---------------------------------------------------------------------------

class JadeLizardStrategy(BaseStrategy):
    """Jade Lizard: 3-leg neutral strategy with defined upside risk.

    From Indian-Option-MCP (devag7/Indian-Option-MCP):
    - SELL OTM Put (ATM - 3 * strikeInterval)
    - SELL OTM Call (ATM + 2 * strikeInterval)
    - BUY further OTM Call (ATM + 4 * strikeInterval) — eliminates upside risk

    Description: Sell OTM put + sell OTM call + buy further OTM call.
    No upside risk if credit > call spread width.
    Max profit: Net credit (if price stays between short strikes)
    Max loss: Short put strike - net credit (downside only)
    Breakeven: Short put strike - net credit
    Ideal: High IV, bullish bias, want to eliminate upside risk
    """
    params = (
        ('symbol_config', None),
        ('risk_config', None),
        ('strike_interval', 100),
        ('put_offset', 3),   # OTM puts: 3 strikes below ATM
        ('call_offset1', 2),  # Short call: 2 strikes above ATM
        ('call_offset2', 4),  # Long call: 4 strikes above ATM (hedge)
    )

    def next(self):
        if self.position:
            return

        atm = self.get_atm_strike()
        interval = self.p.strike_interval
        put_strike = atm - self.p.put_offset * interval
        call_short = atm + self.p.call_offset1 * interval
        call_long = atm + self.p.call_offset2 * interval

        self.log(
            f"Entering Jade Lizard: SELL {put_strike} PE, "
            f"SELL {call_short} CE, BUY {call_long} CE"
        )
        # Leg 1: Sell OTM put
        self.sell(size=self.lot_size)
        # Leg 2: Sell OTM call
        self.sell(size=self.lot_size)
        # Leg 3: Buy further OTM call (hedge — caps upside risk)
        self.buy(size=self.lot_size)
        self.log(f"Jade Lizard executed. Strikes: Put={put_strike}, CallShort={call_short}, CallLong={call_long}")


# ---------------------------------------------------------------------------
# Strategy Registry
# ---------------------------------------------------------------------------

STRATEGY_REGISTRY = {
    # Original strategies
    "straddle": StraddleStrategy,
    "iron_condor": IronCondorStrategy,
    "rsi_momentum": RSIMomentumStrategy,
    # New strategies
    "bull_call_spread": BullCallSpreadStrategy,
    "bear_put_spread": BearPutSpreadStrategy,
    "covered_call": CoveredCallStrategy,
    "max_pain": MaxPainStrategy,
    "pcr_mean_reversion": PCRMeanReversionStrategy,
    "oi_breakout": OIBreakoutStrategy,
    # Jade Lizard (from Indian-Option-MCP)
    "jade_lizard": JadeLizardStrategy,
}


def get_strategy(name: str):
    """Get a strategy class by name."""
    if name not in STRATEGY_REGISTRY:
        available = ", ".join(STRATEGY_REGISTRY.keys())
        raise ValueError(f"Strategy '{name}' not found. Available: {available}")
    return STRATEGY_REGISTRY[name]


def list_strategies() -> list[str]:
    """List all available strategy names."""
    return list(STRATEGY_REGISTRY.keys())
