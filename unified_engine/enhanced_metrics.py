"""Enhanced backtest metrics.

Adapted from HKUDS/Vibe-Trading (agent/backtest/metrics.py).
Provides comprehensive performance metrics for backtests.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def calc_metrics(
    equity_curve: pd.Series,
    initial_cash: float = 100000.0,
    trades: list[dict] | None = None,
    bars_per_year: int = 252,
) -> dict:
    """Calculate comprehensive backtest metrics.

    Args:
        equity_curve: Daily equity values
        initial_cash: Starting capital
        trades: List of trade dicts with 'pnl' key
        bars_per_year: Trading days per year (252 for daily)

    Returns:
        Dictionary of performance metrics
    """
    if equity_curve.empty or len(equity_curve) < 2:
        return _empty_metrics(initial_cash)

    returns = equity_curve.pct_change().dropna()
    total_return = (equity_curve.iloc[-1] - initial_cash) / initial_cash * 100

    # Annualized return
    n_periods = len(returns)
    if n_periods > 0:
        total_return_decimal = equity_curve.iloc[-1] / initial_cash - 1
        annualized_return = (1 + total_return_decimal) ** (bars_per_year / n_periods) - 1
    else:
        annualized_return = 0.0

    # Volatility (annualized)
    volatility = returns.std() * np.sqrt(bars_per_year) * 100 if len(returns) > 1 else 0.0

    # Sharpe ratio (assuming 0% risk-free rate for simplicity)
    if returns.std() > 0:
        sharpe = returns.mean() / returns.std() * np.sqrt(bars_per_year)
    else:
        sharpe = 0.0

    # Max drawdown
    cumulative = equity_curve / equity_curve.iloc[0]
    running_max = cumulative.cummax()
    drawdown = (cumulative - running_max) / running_max * 100
    max_drawdown = drawdown.min()

    # Trade statistics
    trade_stats = {}
    if trades:
        pnls = [t.get("pnl", t.get("net_pnl", 0)) for t in trades]
        winners = [p for p in pnls if p > 0]
        losers = [p for p in pnls if p < 0]
        trade_stats = {
            "total_trades": len(pnls),
            "winning_trades": len(winners),
            "losing_trades": len(losers),
            "win_rate_pct": len(winners) / len(pnls) * 100 if pnls else 0,
            "avg_win": np.mean(winners) if winners else 0,
            "avg_loss": np.mean(losers) if losers else 0,
            "profit_factor": abs(sum(winners) / sum(losers)) if losers and sum(losers) != 0 else float("inf"),
            "largest_win": max(winners) if winners else 0,
            "largest_loss": min(losers) if losers else 0,
        }

    return {
        "initial_capital": initial_cash,
        "final_equity": float(equity_curve.iloc[-1]),
        "total_return_pct": round(total_return, 2),
        "annualized_return_pct": round(annualized_return * 100, 2),
        "volatility_pct": round(volatility, 2),
        "sharpe_ratio": round(sharpe, 3),
        "max_drawdown_pct": round(max_drawdown, 2),
        "num_periods": n_periods,
        **trade_stats,
    }


def _empty_metrics(initial_cash: float) -> dict:
    return {
        "initial_capital": initial_cash,
        "final_equity": initial_cash,
        "total_return_pct": 0.0,
        "annualized_return_pct": 0.0,
        "volatility_pct": 0.0,
        "sharpe_ratio": 0.0,
        "max_drawdown_pct": 0.0,
        "num_periods": 0,
    }


def win_rate_and_stats(trades: list[dict]) -> dict:
    """Calculate win rate and trade statistics."""
    if not trades:
        return {"total": 0, "win_rate": 0.0}
    pnls = [t.get("pnl", t.get("net_pnl", 0)) for t in trades]
    winners = [p for p in pnls if p > 0]
    return {
        "total": len(pnls),
        "winners": len(winners),
        "losers": len(pnls) - len(winners),
        "win_rate": len(winners) / len(pnls) * 100,
        "avg_win": np.mean(winners) if winners else 0,
        "avg_loss": np.mean([p for p in pnls if p < 0]) if any(p < 0 for p in pnls) else 0,
    }
