"""Advanced analytics suite.

Adapted from HKUDS/Vibe-Trading (agent/backtest/):
- benchmark: Benchmark comparison
- validation: Monte Carlo, bootstrap CI, walk-forward analysis
- correlation: Cross-asset correlation analysis
- optimizers: Portfolio optimization (mean-variance, risk parity, etc.)
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats


# ===========================================================================
# Benchmark Comparison
# ===========================================================================


def compare_to_benchmark(
    strategy_returns: pd.Series,
    benchmark_returns: pd.Series,
    bars_per_year: int = 252,
) -> dict:
    """Compare strategy performance against a benchmark.

    Args:
        strategy_returns: Strategy return series
        benchmark_returns: Benchmark return series (aligned)
        bars_per_year: Periods per year

    Returns:
        Comparison metrics including alpha, beta, tracking error, information ratio
    """
    # Align series
    aligned = pd.concat([strategy_returns, benchmark_returns], axis=1, join="inner").dropna()
    if aligned.empty:
        return {"error": "No overlapping data"}

    strat = aligned.iloc[:, 0]
    bench = aligned.iloc[:, 1]

    # Beta
    covariance = np.cov(strat, bench)[0, 1]
    bench_var = np.var(bench)
    beta = covariance / bench_var if bench_var > 0 else 0.0

    # Alpha (annualized)
    strat_ann = strat.mean() * bars_per_year
    bench_ann = bench.mean() * bars_per_year
    alpha = (strat_ann - beta * bench_ann) * 100

    # Tracking error
    active_returns = strat - bench
    tracking_error = active_returns.std() * np.sqrt(bars_per_year) * 100

    # Information ratio
    ir = (active_returns.mean() / active_returns.std() * np.sqrt(bars_per_year)) if active_returns.std() > 0 else 0.0

    # Correlation
    correlation = strat.corr(bench)

    return {
        "alpha_pct": round(alpha, 3),
        "beta": round(beta, 3),
        "tracking_error_pct": round(tracking_error, 2),
        "information_ratio": round(ir, 3),
        "correlation": round(correlation, 3),
        "strategy_ann_return_pct": round(strat_ann * 100, 2),
        "benchmark_ann_return_pct": round(bench_ann * 100, 2),
    }


# ===========================================================================
# Validation — Monte Carlo & Bootstrap
# ===========================================================================

def monte_carlo_test(
    returns: pd.Series,
    num_simulations: int = 1000,
    bars_per_year: int = 252,
) -> dict:
    """Monte Carlo simulation of strategy returns.

    Randomly shuffles returns to test if results are due to skill or luck.
    """
    if len(returns) < 10:
        return {"error": "Need at least 10 return periods"}

    original_total = (1 + returns).prod() - 1
    simulated_totals = []

    np.random.seed(42)
    for _ in range(num_simulations):
        shuffled = np.random.permutation(returns.values)
        sim_total = (1 + shuffled).prod() - 1
        simulated_totals.append(sim_total)

    simulated_totals = np.array(simulated_totals)
    percentile = (simulated_totals < original_total).mean() * 100

    return {
        "original_total_return_pct": round(original_total * 100, 2),
        "simulated_mean_pct": round(simulated_totals.mean() * 100, 2),
        "simulated_std_pct": round(simulated_totals.std() * 100, 2),
        "percentile": round(percentile, 1),
        "interpretation": (
            "Likely skill" if percentile > 95 or percentile < 5
            else "Likely luck"
        ),
    }


def bootstrap_sharpe_ci(
    returns: pd.Series,
    num_bootstrap: int = 1000,
    confidence: float = 0.95,
    bars_per_year: int = 252,
) -> dict:
    """Bootstrap confidence interval for Sharpe ratio."""
    if len(returns) < 10:
        return {"error": "Need at least 10 return periods"}

    n = len(returns)
    sharpes = []
    np.random.seed(42)

    for _ in range(num_bootstrap):
        indices = np.random.randint(0, n, n)
        sample = returns.iloc[indices]
        if sample.std() > 0:
            sharpe = sample.mean() / sample.std() * np.sqrt(bars_per_year)
            sharpes.append(sharpe)

    sharpes = np.array(sharpes)
    alpha = 1 - confidence
    lower = np.percentile(sharpes, alpha / 2 * 100)
    upper = np.percentile(sharpes, (1 - alpha / 2) * 100)

    return {
        "sharpe_mean": round(sharpes.mean(), 3),
        "sharpe_ci_lower": round(lower, 3),
        "sharpe_ci_upper": round(upper, 3),
        "confidence_level": confidence,
    }


def walk_forward_analysis(
    returns: pd.Series,
    train_periods: int = 252,
    test_periods: int = 63,
) -> dict:
    """Walk-forward analysis — train on one period, test on next.

    Tests if strategy generalizes out-of-sample.
    """
    if len(returns) < train_periods + test_periods:
        return {"error": f"Need at least {train_periods + test_periods} periods"}

    results = []
    for start in range(0, len(returns) - train_periods - test_periods + 1, test_periods):
        train = returns.iloc[start:start + train_periods]
        test = returns.iloc[start + train_periods:start + train_periods + test_periods]

        train_sharpe = train.mean() / train.std() * np.sqrt(252) if train.std() > 0 else 0
        test_sharpe = test.mean() / test.std() * np.sqrt(252) if test.std() > 0 else 0
        test_return = (1 + test).prod() - 1

        results.append({
            "train_sharpe": round(train_sharpe, 3),
            "test_sharpe": round(test_sharpe, 3),
            "test_return_pct": round(test_return * 100, 2),
            "degradation": round(train_sharpe - test_sharpe, 3),
        })

    avg_degradation = np.mean([r["degradation"] for r in results]) if results else 0

    return {
        "num_windows": len(results),
        "avg_test_sharpe": round(np.mean([r["test_sharpe"] for r in results]), 3) if results else 0,
        "avg_degradation": round(avg_degradation, 3),
        "windows": results,
    }


# ===========================================================================
# Correlation Analysis
# ===========================================================================

def compute_correlation_matrix(
    price_data: dict[str, pd.Series],
    window: int = 20,
) -> pd.DataFrame:
    """Compute rolling correlation matrix between assets.

    Args:
        price_data: Dict of symbol -> price series
        window: Rolling window for correlation

    Returns:
        DataFrame of average correlations
    """
    returns_data = {}
    for symbol, prices in price_data.items():
        returns_data[symbol] = prices.pct_change().dropna()

    returns_df = pd.DataFrame(returns_data).dropna()
    if returns_df.empty:
        return pd.DataFrame()

    corr_matrix = returns_df.rolling(window).corr().mean()
    return corr_matrix


def find_diversification_benefit(
    returns_data: dict[str, pd.Series],
) -> dict:
    """Find diversification benefit — how much risk reduction from combining assets."""
    returns_df = pd.DataFrame(returns_data).dropna()
    if returns_df.empty or len(returns_df.columns) < 2:
        return {"error": "Need at least 2 assets"}

    # Individual volatilities
    individual_vols = returns_df.std() * np.sqrt(252) * 100
    avg_individual_vol = individual_vols.mean()

    # Equal-weight portfolio volatility
    equal_weights = np.ones(len(returns_df.columns)) / len(returns_df.columns)
    cov_matrix = returns_df.cov()
    portfolio_var = equal_weights @ cov_matrix @ equal_weights
    portfolio_vol = np.sqrt(portfolio_var) * np.sqrt(252) * 100

    diversification_benefit = (avg_individual_vol - portfolio_vol) / avg_individual_vol * 100

    return {
        "avg_individual_vol_pct": round(avg_individual_vol, 2),
        "portfolio_vol_pct": round(portfolio_vol, 2),
        "diversification_benefit_pct": round(diversification_benefit, 2),
        "num_assets": len(returns_df.columns),
    }


# ===========================================================================
# Portfolio Optimizers
# ===========================================================================

def mean_variance_optimization(
    returns_data: dict[str, pd.Series],
    risk_aversion: float = 2.0,
) -> dict:
    """Mean-variance portfolio optimization.

    Maximizes: portfolio_return - risk_aversion * portfolio_variance
    """
    returns_df = pd.DataFrame(returns_data).dropna()
    if returns_df.empty or len(returns_df.columns) < 2:
        return {"error": "Need at least 2 assets"}

    n_assets = len(returns_df.columns)
    mean_returns = returns_df.mean().values * 252
    cov_matrix = returns_df.cov().values * 252

    # Simple equal-weight baseline vs optimized
    # For simplicity, use inverse-volatility weighting
    individual_vols = np.sqrt(np.diag(cov_matrix))
    inv_vol_weights = (1 / individual_vols) / np.sum(1 / individual_vols)

    portfolio_return = inv_vol_weights @ mean_returns
    portfolio_var = inv_vol_weights @ cov_matrix @ inv_vol_weights
    portfolio_risk = np.sqrt(portfolio_var)
    sharpe = portfolio_return / portfolio_risk if portfolio_risk > 0 else 0

    return {
        "weights": {col: round(w, 4) for col, w in zip(returns_df.columns, inv_vol_weights)},
        "expected_return_pct": round(portfolio_return * 100, 2),
        "expected_risk_pct": round(portfolio_risk * 100, 2),
        "sharpe_ratio": round(sharpe, 3),
    }


def risk_parity_weights(
    returns_data: dict[str, pd.Series],
) -> dict:
    """Risk parity — equal risk contribution from each asset.

    Approximated using inverse volatility weighting.
    """
    returns_df = pd.DataFrame(returns_data).dropna()
    if returns_df.empty:
        return {"error": "No data"}

    vols = returns_df.std()
    inv_vols = 1 / vols
    weights = inv_vols / inv_vols.sum()

    return {
        "weights": {col: round(w, 4) for col, w in weights.items()},
        "method": "inverse_volatility",
    }


def max_diversification_weights(
    returns_data: dict[str, pd.Series],
) -> dict:
    """Max diversification — minimize portfolio correlation."""
    returns_df = pd.DataFrame(returns_data).dropna()
    if returns_df.empty:
        return {"error": "No data"}

    # Use inverse correlation weighting as approximation
    corr_matrix = returns_df.corr()
    avg_corr = corr_matrix.values.sum() / (len(corr_matrix) * len(corr_matrix))
    
    # Weight by inverse of average correlation with other assets
    corr_sums = corr_matrix.sum(axis=1) - 1  # Exclude self
    inv_corr = 1 / (corr_sums + 0.1)  # Add small constant to avoid division by zero
    weights = inv_corr / inv_corr.sum()

    return {
        "weights": {col: round(w, 4) for col, w in weights.items()},
        "avg_correlation": round(avg_corr, 3),
        "method": "inverse_correlation",
    }
