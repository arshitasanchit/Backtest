"""Risk analysis (X-ray) for portfolios.

Adapted from HKUDS/Vibe-Trading (agent/backtest/risk_xray.py).
Provides concentration, exposure, volatility, drawdown, and tail risk analysis.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def compute_risk_xray(
    returns: pd.Series,
    weights: np.ndarray | None = None,
    bars_per_year: int = 252,
) -> dict:
    """Compute comprehensive risk metrics.

    Args:
        returns: Portfolio return series
        weights: Optional position weights
        bars_per_year: Trading periods per year

    Returns:
        Dictionary of risk metrics
    """
    if returns.empty or len(returns) < 2:
        return _empty_risk()

    result = {}

    # Volatility (annualized)
    vol = returns.std() * np.sqrt(bars_per_year) * 100
    result["volatility_pct"] = round(vol, 2)

    # Downside deviation
    downside = returns[returns < 0]
    downside_dev = downside.std() * np.sqrt(bars_per_year) * 100 if len(downside) > 0 else 0.0
    result["downside_deviation_pct"] = round(downside_dev, 2)

    # Max drawdown
    cumulative = (1 + returns).cumprod()
    running_max = cumulative.cummax()
    drawdown = (cumulative - running_max) / running_max * 100
    result["max_drawdown_pct"] = round(drawdown.min(), 2)

    # Average drawdown
    result["avg_drawdown_pct"] = round(drawdown[drawdown < 0].mean(), 2) if (drawdown < 0).any() else 0.0

    # VaR (Value at Risk) at 95% and 99%
    result["var_95_pct"] = round(np.percentile(returns, 5) * 100, 2)
    result["var_99_pct"] = round(np.percentile(returns, 1) * 100, 2)

    # CVaR (Conditional VaR / Expected Shortfall)
    var_95 = np.percentile(returns, 5)
    cvar_95 = returns[returns <= var_95].mean() * 100 if (returns <= var_95).any() else 0.0
    result["cvar_95_pct"] = round(cvar_95, 2)

    # Skewness and Kurtosis
    result["skewness"] = round(returns.skew(), 3)
    result["kurtosis"] = round(returns.kurt(), 3)

    # Concentration (if weights provided)
    if weights is not None and len(weights) > 0:
        weights = np.abs(weights)
        weights = weights / weights.sum() if weights.sum() > 0 else weights
        hhi = np.sum(weights ** 2)  # Herfindahl-Hirschman Index
        result["concentration_hhi"] = round(hhi, 4)
        result["effective_positions"] = round(1 / hhi, 1) if hhi > 0 else 0
        result["max_position_pct"] = round(weights.max() * 100, 2)

    # Tail risk (worst 5 days)
    worst_5 = returns.nsmallest(5)
    result["worst_5_avg_pct"] = round(worst_5.mean() * 100, 2)

    return result


def _empty_risk() -> dict:
    return {
        "volatility_pct": 0.0,
        "downside_deviation_pct": 0.0,
        "max_drawdown_pct": 0.0,
        "avg_drawdown_pct": 0.0,
        "var_95_pct": 0.0,
        "var_99_pct": 0.0,
        "cvar_95_pct": 0.0,
        "skewness": 0.0,
        "kurtosis": 0.0,
    }


def drawdown_analysis(equity_curve: pd.Series) -> dict:
    """Detailed drawdown analysis."""
    if equity_curve.empty:
        return {}

    cumulative = equity_curve / equity_curve.iloc[0]
    running_max = cumulative.cummax()
    drawdown = (cumulative - running_max) * 100

    # Find drawdown periods
    in_drawdown = drawdown < 0
    drawdown_periods = []
    start = None
    for i, dd in enumerate(in_drawdown):
        if dd and start is None:
            start = i
        elif not dd and start is not None:
            period_dd = drawdown.iloc[start:i]
            drawdown_periods.append({
                "start_idx": start,
                "end_idx": i - 1,
                "max_dd_pct": round(period_dd.min(), 2),
                "duration": i - start,
            })
            start = None

    return {
        "max_drawdown_pct": round(drawdown.min(), 2),
        "num_drawdown_periods": len(drawdown_periods),
        "avg_drawdown_depth_pct": round(
            np.mean([p["max_dd_pct"] for p in drawdown_periods]), 2
        ) if drawdown_periods else 0.0,
        "avg_drawdown_duration": round(
            np.mean([p["duration"] for p in drawdown_periods]), 1
        ) if drawdown_periods else 0.0,
        "periods": drawdown_periods[:10],  # Top 10
    }
