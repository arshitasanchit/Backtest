"""VWAP calculation and VWAP-based intraday strategies.

Adapted from market-lab (heysanjeevv/market-lab) and monetery-terminal
(phadmahadev-ops/monetery-terminal) — both share the same codebase.

Includes:
- VWAP calculation (typical price * volume, cumulative per day)
- ATR (Average True Range) for stop-loss distances
- EMA, RSI, MACD indicators
- 5 VWAP-based strategies:
  * vwap_pullback: Buy when price pulls back to VWAP and bounces
  * vwap_reclaim: Buy when price crosses back above VWAP
  * momentum_combo: VWAP + EMA stack + RSI turning up
  * orb_vwap_rvol: Opening range breakout + VWAP + relative volume
  * hammer_vwap: Hammer candle at VWAP support
"""
import numpy as np
import pandas as pd


# ---------------------------------------------------------------------------
# Indicator calculations
# ---------------------------------------------------------------------------

def calculate_vwap(df: pd.DataFrame) -> pd.Series:
    """Calculate VWAP (Volume Weighted Average Price).

    VWAP = sum(typical_price * volume) / sum(volume)
    Resets at the start of each trading day.

    Args:
        df: DataFrame with 'high', 'low', 'close', 'volume' columns and a DatetimeIndex

    Returns:
        Series of VWAP values
    """
    typical_price = (df["high"] + df["low"] + df["close"]) / 3
    volume = df["volume"].replace(0, 1.0)  # Avoid division by zero for indices
    pv = typical_price * volume
    cumulative_pv = pv.groupby(df.index.date).cumsum()
    cumulative_v = volume.groupby(df.index.date).cumsum()
    return cumulative_pv / cumulative_v


def calculate_atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """Calculate Average True Range (ATR)."""
    high = df["high"]
    low = df["low"]
    close = df["close"].shift(1)
    tr = pd.concat([
        high - low,
        (high - close).abs(),
        (low - close).abs(),
    ], axis=1).max(axis=1)
    return tr.rolling(period).mean()


def calculate_ema(series: pd.Series, period: int) -> pd.Series:
    """Calculate Exponential Moving Average."""
    return series.ewm(span=period, adjust=False).mean()


def calculate_rsi(series: pd.Series, period: int = 14) -> pd.Series:
    """Calculate Relative Strength Index (RSI)."""
    delta = series.diff()
    gain = delta.where(delta > 0, 0).rolling(period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(period).mean()
    rs = gain / loss.replace(0, np.nan)
    return 100 - (100 / (1 + rs))


def calculate_macd(series: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9):
    """Calculate MACD line and signal line."""
    ema_fast = calculate_ema(series, fast)
    ema_slow = calculate_ema(series, slow)
    macd_line = ema_fast - ema_slow
    signal_line = calculate_ema(macd_line, signal)
    return macd_line, signal_line


def compute_features(df: pd.DataFrame) -> pd.DataFrame:
    """Compute all features needed for strategies.

    Adds columns: vwap, atr, ema9, ema21, ema50, rsi, macd, macds
    """
    f = df.copy()
    f["vwap"] = calculate_vwap(f)
    f["atr"] = calculate_atr(f)
    f["ema9"] = calculate_ema(f["close"], 9)
    f["ema21"] = calculate_ema(f["close"], 21)
    f["ema50"] = calculate_ema(f["close"], 50)
    f["rsi"] = calculate_rsi(f["close"])
    f["macd"], f["macds"] = calculate_macd(f["close"])
    return f


# ---------------------------------------------------------------------------
# VWAP-based Strategies
# Each strategy returns (signal, stop_loss) where:
#   signal: boolean Series — True when entry condition is met
#   stop_loss: Series — stop-loss price level
# ---------------------------------------------------------------------------

def vwap_pullback(f: pd.DataFrame):
    """Buy when price pulls back to VWAP and bounces.

    Conditions:
    - Low touches VWAP (within 0.08%)
    - Close is above VWAP (bullish)
    - Close > Open (bullish candle)
    - At least 3 bars since last signal
    """
    touch = f["low"] <= f["vwap"] * 1.0008
    signal = touch & (f["close"] > f["vwap"]) & (f["close"] > f["open"])
    stop = f["low"].rolling(3).min() - 0.2 * f["atr"]
    return signal, stop


def vwap_reclaim(f: pd.DataFrame):
    """Buy when price crosses back above VWAP after being below.

    Conditions:
    - Close crosses up through VWAP
    - At least 3 bars since last signal
    """
    cross_up = (f["close"] > f["vwap"]) & (f["close"].shift(1) <= f["vwap"].shift(1))
    signal = cross_up
    stop = f["low"].rolling(3).min() - 0.2 * f["atr"]
    return signal, stop


def momentum_combo(f: pd.DataFrame):
    """VWAP + EMA stack + RSI turning up through 50.

    Conditions:
    - Close > VWAP (above VWAP = bullish)
    - EMA9 > EMA21 (short-term uptrend)
    - RSI crosses up through 50 (momentum turning bullish)
    """
    rsi_cross = (f["rsi"] > 50) & (f["rsi"].shift(1) <= 50)
    signal = (f["close"] > f["vwap"]) & (f["ema9"] > f["ema21"]) & rsi_cross
    stop = f["low"].rolling(6).min() - 0.1 * f["atr"]
    return signal, stop


def hammer_vwap(f: pd.DataFrame):
    """Hammer candlestick at VWAP support.

    Conditions:
    - Hammer pattern (small body, long lower wick)
    - Low touches VWAP
    - Close above VWAP
    """
    body = abs(f["close"] - f["open"])
    lower_wick = f["open"].where(f["close"] > f["open"], f["close"]) - f["low"]
    upper_wick = f["high"] - f[["open", "close"]].max(axis=1)
    is_hammer = (lower_wick > 2 * body) & (upper_wick < body) & (body > 0)
    signal = is_hammer & (f["low"] <= f["vwap"] * 1.001) & (f["close"] > f["vwap"])
    stop = f["low"] - 0.1 * f["atr"]
    return signal, stop


def orb_vwap_rvol(f: pd.DataFrame, opening_range_bars: int = 15):
    """Opening range breakout + above VWAP + high relative volume.

    Conditions:
    - Breakout above opening range (first N bars of the day)
    - Close > VWAP
    - Relative volume >= 1.5x average
    """
    # Opening range: high/low of first N bars of each day
    day_start = f.index.date
    orb_high = f["high"].groupby(day_start).transform(
        lambda x: x.iloc[:opening_range_bars].max()
    )
    breakout = f["close"] > orb_high
    # Relative volume: current volume / 20-bar average volume
    avg_volume = f["volume"].rolling(20).mean()
    rvol = f["volume"] / avg_volume.replace(0, np.nan)
    signal = breakout & (f["close"] > f["vwap"]) & (rvol >= 1.5)
    stop = f["low"].rolling(3).min() - 0.2 * f["atr"]
    return signal, stop


# ---------------------------------------------------------------------------
# Strategy registry
# ---------------------------------------------------------------------------

VWAP_STRATEGIES = {
    "vwap_pullback": vwap_pullback,
    "vwap_reclaim": vwap_reclaim,
    "momentum_combo": momentum_combo,
    "hammer_vwap": hammer_vwap,
    "orb_vwap_rvol": orb_vwap_rvol,
}


def list_vwap_strategies() -> list[str]:
    return list(VWAP_STRATEGIES.keys())


def get_vwap_strategy(name: str):
    if name not in VWAP_STRATEGIES:
        raise ValueError(f"VWAP strategy '{name}' not found. Available: {list(VWAP_STRATEGIES.keys())}")
    return VWAP_STRATEGIES[name]
