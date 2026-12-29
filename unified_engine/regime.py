"""Market regime detection.

Adapted from HKUDS/Vibe-Trading (agent/backtest/regime.py).
Detects bull/bear/sideways market regimes based on price action.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def detect_regimes(
    price_series: pd.Series,
    lookback: int = 20,
    bull_threshold: float = 0.02,
    bear_threshold: float = -0.02,
) -> pd.Series:
    """Detect market regimes (bull/bear/sideways) based on returns.

    Args:
        price_series: Price data with DatetimeIndex
        lookback: Number of periods for return calculation
        bull_threshold: Return above which market is bullish
        bear_threshold: Return below which market is bearish

    Returns:
        Series of regime labels: "bull", "bear", "sideways"
    """
    returns = price_series.pct_change(lookback)

    regimes = pd.Series("sideways", index=price_series.index)
    regimes[returns > bull_threshold] = "bull"
    regimes[returns < bear_threshold] = "bear"

    return regimes


def compute_regime_timeline(
    price_series: pd.Series,
    lookback: int = 20,
) -> list[dict]:
    """Compute regime timeline with start/end dates.

    Returns:
        List of regime episodes with start, end, and type
    """
    regimes = detect_regimes(price_series, lookback)

    episodes = []
    current_regime = regimes.iloc[0] if len(regimes) > 0 else "sideways"
    start_date = regimes.index[0] if len(regimes) > 0 else None

    for i in range(1, len(regimes)):
        if regimes.iloc[i] != current_regime:
            episodes.append({
                "regime": current_regime,
                "start": start_date,
                "end": regimes.index[i - 1],
                "duration": i - regimes.index.get_loc(start_date),
            })
            current_regime = regimes.iloc[i]
            start_date = regimes.index[i]

    # Last episode
    if start_date is not None:
        episodes.append({
            "regime": current_regime,
            "start": start_date,
            "end": regimes.index[-1],
            "duration": len(regimes) - regimes.index.get_loc(start_date),
        })

    return episodes


def regime_stats(regimes: pd.Series) -> dict:
    """Summary statistics of regime distribution."""
    counts = regimes.value_counts()
    total = len(regimes)
    return {
        "bull_pct": round(counts.get("bull", 0) / total * 100, 1) if total > 0 else 0,
        "bear_pct": round(counts.get("bear", 0) / total * 100, 1) if total > 0 else 0,
        "sideways_pct": round(counts.get("sideways", 0) / total * 100, 1) if total > 0 else 0,
        "total_periods": total,
    }


def compute_edge_density(
    returns: pd.Series,
    regime_labels: pd.Series,
    regime: str = "bull",
) -> dict:
    """Compute edge density — how often a regime produces positive returns.

    Args:
        returns: Return series
        regime_labels: Regime labels aligned with returns
        regime: Target regime ("bull", "bear", "sideways")

    Returns:
        Edge statistics for the target regime
    """
    mask = regime_labels == regime
    if not mask.any():
        return {"regime": regime, "edge_density": 0.0, "avg_return": 0.0}

    regime_returns = returns[mask]
    positive = (regime_returns > 0).sum()
    edge_density = positive / len(regime_returns) * 100

    return {
        "regime": regime,
        "edge_density_pct": round(edge_density, 1),
        "avg_return_pct": round(regime_returns.mean() * 100, 3),
        "total_occurrences": int(mask.sum()),
        "positive_occurrence": int(positive),
    }
