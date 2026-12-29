"""Backtesting module for options strategies.

Provides:
- Bar-by-bar backtest engine for options strategies
- Jade Lizard backtest with leg-by-leg P&L
- Max Pain Call Writing backtest
- Trade tracking with Indian charges
- Performance metrics (P&L, win rate, drawdown, profit factor)

Inspired by arshitasanchit/Backtest (metrics) and market-lab (cost model).
"""
import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

import numpy as np
import pandas as pd

from indian_costs import IndianCostModel, Segment, ProductType
from financial_math import black_scholes_greeks

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Data Models
# ---------------------------------------------------------------------------

@dataclass
class OptionLeg:
    """One leg of an options strategy."""
    strike: float
    option_type: str  # "CE" or "PE"
    side: str  # "BUY" or "SELL"
    quantity: int
    entry_price: float
    exit_price: float = 0.0
    entry_time: Optional[datetime] = None
    exit_time: Optional[datetime] = None

    @property
    def pnl(self) -> float:
        if self.side == "BUY":
            return (self.exit_price - self.entry_price) * self.quantity
        else:
            return (self.entry_price - self.exit_price) * self.quantity


@dataclass
class StrategyTrade:
    """A complete strategy trade with all legs."""
    strategy_name: str
    entry_time: datetime
    exit_time: Optional[datetime] = None
    legs: list[OptionLeg] = field(default_factory=list)
    gross_pnl: float = 0.0
    charges: float = 0.0
    net_pnl: float = 0.0

    def calculate_pnl(self):
        self.gross_pnl = sum(leg.pnl for leg in self.legs)
        self.net_pnl = self.gross_pnl - self.charges


@dataclass
class BacktestResult:
    strategy_name: str
    trades: list[StrategyTrade] = field(default_factory=list)
    initial_capital: float = 100000.0
    final_capital: float = 100000.0
    total_pnl: float = 0.0
    total_charges: float = 0.0
    win_rate: float = 0.0
    max_drawdown: float = 0.0
    profit_factor: float = 0.0
    sharpe_ratio: float = 0.0
    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0

    def calculate_metrics(self):
        self.total_trades = len(self.trades)
        if self.total_trades == 0:
            return

        pnls = [t.net_pnl for t in self.trades]
        self.total_pnl = sum(pnls)
        self.total_charges = sum(t.charges for t in self.trades)
        self.final_capital = self.initial_capital + self.total_pnl

        winners = [p for p in pnls if p > 0]
        losers = [p for p in pnls if p < 0]
        self.winning_trades = len(winners)
        self.losing_trades = len(losers)
        self.win_rate = (len(winners) / self.total_trades) * 100

        gross_profit = sum(winners) if winners else 0
        gross_loss = abs(sum(losers)) if losers else 0
        self.profit_factor = gross_profit / gross_loss if gross_loss > 0 else float('inf')

        # Max drawdown
        cumulative = np.cumsum([self.initial_capital] + pnls)
        peak = np.maximum.accumulate(cumulative)
        drawdown = (peak - cumulative) / peak * 100
        self.max_drawdown = float(np.max(drawdown)) if len(drawdown) > 0 else 0.0

        # Sharpe ratio (annualized, assuming 252 trading days)
        if len(pnls) > 1:
            returns = np.array(pnls) / self.initial_capital
            self.sharpe_ratio = float(np.mean(returns) / np.std(returns) * np.sqrt(252)) if np.std(returns) > 0 else 0.0

    def summary(self) -> dict:
        return {
            "strategy": self.strategy_name,
            "total_trades": self.total_trades,
            "winning_trades": self.winning_trades,
            "losing_trades": self.losing_trades,
            "win_rate_pct": round(self.win_rate, 2),
            "total_pnl": round(self.total_pnl, 2),
            "total_charges": round(self.total_charges, 2),
            "net_pnl": round(self.total_pnl - self.total_charges, 2),
            "initial_capital": self.initial_capital,
            "final_capital": round(self.final_capital, 2),
            "return_pct": round((self.final_capital - self.initial_capital) / self.initial_capital * 100, 2),
            "max_drawdown_pct": round(self.max_drawdown, 2),
            "profit_factor": round(self.profit_factor, 2) if self.profit_factor != float('inf') else "inf",
            "sharpe_ratio": round(self.sharpe_ratio, 3),
        }


# ---------------------------------------------------------------------------
# Backtest Engine
# ---------------------------------------------------------------------------

class OptionsBacktestEngine:
    """Bar-by-bar backtest engine for options strategies.

    Simulates entry/exit of multi-leg options strategies using
    historical option chain data, with realistic Indian charges.
    """

    def __init__(
        self,
        initial_capital: float = 100000.0,
        lot_size: int = 25,
    ):
        self.initial_capital = initial_capital
        self.lot_size = lot_size
        self.cost_model = IndianCostModel(product=ProductType.NRML)

    # -- Jade Lizard Backtest ---------------------------------------------

    def backtest_jade_lizard(
        self,
        option_chain_df: pd.DataFrame,
        atm_strike: float,
        strike_interval: float = 100,
        put_offset: int = 3,
        call_offset1: int = 2,
        call_offset2: int = 4,
        hold_bars: int = 60,  # Hold for 60 bars (1 hour if 1-min data)
    ) -> BacktestResult:
        """Backtest Jade Lizard strategy.

        Args:
            option_chain_df: DataFrame with columns:
                timestamp, strike, ce_ltp, pe_ltp, ce_oi, pe_oi, underlying
            atm_strike: ATM strike at entry
            strike_interval: Distance between strikes
            put_offset: OTM put offset (default 3 strikes below ATM)
            call_offset1: Short call offset (default 2 strikes above ATM)
            call_offset2: Long call offset (default 4 strikes above ATM)
            hold_bars: Number of bars to hold before exit

        Returns:
            BacktestResult with trade details and metrics
        """
        result = BacktestResult(
            strategy_name="jade_lizard",
            initial_capital=self.initial_capital,
        )

        if option_chain_df.empty:
            return result

        # Entry strikes
        put_strike = atm_strike - put_offset * strike_interval
        call_short = atm_strike + call_offset1 * strike_interval
        call_long = atm_strike + call_offset2 * strike_interval

        # Find entry bar (first bar with all three legs available)
        entry_row = option_chain_df[
            (option_chain_df["strike"] == put_strike) |
            (option_chain_df["strike"] == call_short) |
            (option_chain_df["strike"] == call_long)
        ]

        if len(entry_row) < 3:
            log.warning("Not enough strikes available for Jade Lizard")
            return result

        # Get entry prices
        put_row = option_chain_df[option_chain_df["strike"] == put_strike].iloc[0]
        call_short_row = option_chain_df[option_chain_df["strike"] == call_short].iloc[0]
        call_long_row = option_chain_df[option_chain_df["strike"] == call_long].iloc[0]

        entry_time = put_row["timestamp"] if "timestamp" in put_row else datetime.now()

        # Create legs
        legs = [
            OptionLeg(
                strike=put_strike, option_type="PE", side="SELL",
                quantity=self.lot_size, entry_price=float(put_row["pe_ltp"]),
                entry_time=entry_time,
            ),
            OptionLeg(
                strike=call_short, option_type="CE", side="SELL",
                quantity=self.lot_size, entry_price=float(call_short_row["ce_ltp"]),
                entry_time=entry_time,
            ),
            OptionLeg(
                strike=call_long, option_type="CE", side="BUY",
                quantity=self.lot_size, entry_price=float(call_long_row["ce_ltp"]),
                entry_time=entry_time,
            ),
        ]

        # Calculate entry charges
        entry_charges = 0.0
        for leg in legs:
            segment = Segment.INDEX_OPTIONS
            costs = self.cost_model.calculate(
                segment=segment, side=leg.side.lower(),
                price=leg.entry_price, quantity=leg.quantity,
            )
            entry_charges += costs.total

        # Find exit bar (hold_bars later)
        timestamps = sorted(option_chain_df["timestamp"].unique()) if "timestamp" in option_chain_df else []
        if len(timestamps) <= hold_bars:
            exit_idx = len(timestamps) - 1
        else:
            entry_idx = timestamps.index(entry_time) if entry_time in timestamps else 0
            exit_idx = min(entry_idx + hold_bars, len(timestamps) - 1)
        exit_time = timestamps[exit_idx] if timestamps else entry_time

        # Get exit prices
        exit_put_row = option_chain_df[option_chain_df["strike"] == put_strike].iloc[-1]
        exit_call_short_row = option_chain_df[option_chain_df["strike"] == call_short].iloc[-1]
        exit_call_long_row = option_chain_df[option_chain_df["strike"] == call_long].iloc[-1]

        legs[0].exit_price = float(exit_put_row["pe_ltp"])
        legs[0].exit_time = exit_time
        legs[1].exit_price = float(exit_call_short_row["ce_ltp"])
        legs[1].exit_time = exit_time
        legs[2].exit_price = float(exit_call_long_row["ce_ltp"])
        legs[2].exit_time = exit_time

        # Calculate exit charges
        exit_charges = 0.0
        for leg in legs:
            segment = Segment.INDEX_OPTIONS
            costs = self.cost_model.calculate(
                segment=segment, side=leg.side.lower(),
                price=leg.exit_price, quantity=leg.quantity,
            )
            exit_charges += costs.total

        trade = StrategyTrade(
            strategy_name="jade_lizard",
            entry_time=entry_time,
            exit_time=exit_time,
            legs=legs,
            charges=entry_charges + exit_charges,
        )
        trade.calculate_pnl()
        result.trades.append(trade)
        result.calculate_metrics()
        return result

    # -- Max Pain Call Writing Backtest ------------------------------------

    def backtest_max_pain_call_writing(
        self,
        option_chain_df: pd.DataFrame,
        max_pain_strike: float,
        strike_interval: float = 100,
        otm_offset: int = 2,
        hold_bars: int = 60,
    ) -> BacktestResult:
        """Backtest Max Pain Call Writing strategy.

        Sells OTM calls near the max pain strike, expecting price to
        stay at or below max pain until expiry.

        Args:
            option_chain_df: Option chain DataFrame
            max_pain_strike: Current max pain strike
            strike_interval: Distance between strikes
            otm_offset: How many strikes OTM to sell (default 2)
            hold_bars: Bars to hold

        Returns:
            BacktestResult
        """
        result = BacktestResult(
            strategy_name="max_pain_call_writing",
            initial_capital=self.initial_capital,
        )

        if option_chain_df.empty:
            return result

        # Sell OTM call above max pain
        call_strike = max_pain_strike + otm_offset * strike_interval

        call_row = option_chain_df[option_chain_df["strike"] == call_strike]
        if call_row.empty:
            log.warning(f"Call strike {call_strike} not found in option chain")
            return result

        entry_row = call_row.iloc[0]
        entry_time = entry_row["timestamp"] if "timestamp" in entry_row else datetime.now()
        entry_price = float(entry_row["ce_ltp"])

        # Create leg: SELL OTM call
        leg = OptionLeg(
            strike=call_strike, option_type="CE", side="SELL",
            quantity=self.lot_size, entry_price=entry_price,
            entry_time=entry_time,
        )

        # Entry charges
        costs = self.cost_model.calculate(
            segment=Segment.INDEX_OPTIONS, side="sell",
            price=entry_price, quantity=self.lot_size,
        )
        entry_charges = costs.total

        # Exit
        exit_row = call_row.iloc[-1]
        exit_time = exit_row["timestamp"] if "timestamp" in exit_row else entry_time
        exit_price = float(exit_row["ce_ltp"])
        leg.exit_price = exit_price
        leg.exit_time = exit_time

        exit_costs = self.cost_model.calculate(
            segment=Segment.INDEX_OPTIONS, side="sell",
            price=exit_price, quantity=self.lot_size,
        )

        trade = StrategyTrade(
            strategy_name="max_pain_call_writing",
            entry_time=entry_time,
            exit_time=exit_time,
            legs=[leg],
            charges=entry_charges + exit_costs.total,
        )
        trade.calculate_pnl()
        result.trades.append(trade)
        result.calculate_metrics()
        return result

    # -- Generic multi-trade backtest ---------------------------------------

    def run_multiple_trades(
        self,
        option_chain_df: pd.DataFrame,
        strategy_fn,
        min_bars_between_trades: int = 30,
        max_trades: int = 10,
    ) -> BacktestResult:
        """Run multiple trades over the option chain data.

        Args:
            option_chain_df: Option chain DataFrame with timestamp column
            strategy_fn: Function that returns entry strikes given current chain
            min_bars_between_trades: Minimum bars between entries
            max_trades: Maximum number of trades

        Returns:
            BacktestResult with all trades
        """
        result = BacktestResult(
            strategy_name=strategy_fn.__name__ if hasattr(strategy_fn, "__name__") else "custom",
            initial_capital=self.initial_capital,
        )

        if option_chain_df.empty or "timestamp" not in option_chain_df:
            return result

        timestamps = sorted(option_chain_df["timestamp"].unique())
        if len(timestamps) < min_bars_between_trades * 2:
            return result

        last_entry_idx = -min_bars_between_trades
        trades_made = 0

        for i in range(0, len(timestamps) - 1, max(1, min_bars_between_trades // 2)):
            if trades_made >= max_trades:
                break
            if i - last_entry_idx < min_bars_between_trades:
                continue

            current_time = timestamps[i]
            current_chain = option_chain_df[option_chain_df["timestamp"] == current_time]
            if current_chain.empty:
                continue

            # Get ATM strike from underlying price
            underlying = current_chain["underlying"].iloc[0] if "underlying" in current_chain else None
            if underlying is None:
                continue
            atm = round(underlying / 100) * 100

            # Strategy decides entry
            try:
                entry_strikes = strategy_fn(current_chain, atm)
                if entry_strikes is None:
                    continue

                # Execute trade (simplified — enter and exit after hold_bars)
                hold_bars = min(60, len(timestamps) - i - 1)
                if hold_bars < 5:
                    continue
                exit_time = timestamps[i + hold_bars]
                exit_chain = option_chain_df[option_chain_df["timestamp"] == exit_time]

                trade = self._execute_multi_leg_trade(
                    entry_chain=current_chain,
                    exit_chain=exit_chain,
                    entry_strikes=entry_strikes,
                    entry_time=current_time,
                    exit_time=exit_time,
                )
                if trade:
                    result.trades.append(trade)
                    trades_made += 1
                    last_entry_idx = i
            except Exception as e:
                log.warning(f"Trade execution failed at {current_time}: {e}")
                continue

        result.calculate_metrics()
        return result

    def _execute_multi_leg_trade(
        self,
        entry_chain: pd.DataFrame,
        exit_chain: pd.DataFrame,
        entry_strikes: dict,
        entry_time: datetime,
        exit_time: datetime,
    ) -> Optional[StrategyTrade]:
        """Execute a multi-leg options trade."""
        legs = []
        total_charges = 0.0

        for strike_info in entry_strikes:
            strike = strike_info["strike"]
            opt_type = strike_info["option_type"]
            side = strike_info["side"]
            price_col = "ce_ltp" if opt_type == "CE" else "pe_ltp"

            entry_row = entry_chain[entry_chain["strike"] == strike]
            exit_row = exit_chain[exit_chain["strike"] == strike]
            if entry_row.empty or exit_row.empty:
                continue

            entry_price = float(entry_row[price_col].iloc[0])
            exit_price = float(exit_row[price_col].iloc[0])

            leg = OptionLeg(
                strike=strike, option_type=opt_type, side=side,
                quantity=self.lot_size, entry_price=entry_price,
                exit_price=exit_price, entry_time=entry_time, exit_time=exit_time,
            )
            legs.append(leg)

            # Charges
            costs = self.cost_model.calculate(
                segment=Segment.INDEX_OPTIONS, side=side.lower(),
                price=entry_price, quantity=self.lot_size,
            )
            total_charges += costs.total
            costs_exit = self.cost_model.calculate(
                segment=Segment.INDEX_OPTIONS, side=side.lower(),
                price=exit_price, quantity=self.lot_size,
            )
            total_charges += costs_exit.total

        if not legs:
            return None

        trade = StrategyTrade(
            strategy_name="multi_leg",
            entry_time=entry_time,
            exit_time=exit_time,
            legs=legs,
            charges=total_charges,
        )
        trade.calculate_pnl()
        return trade
